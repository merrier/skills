#!/usr/bin/env python3
"""Create local, time-aligned SRT subtitles for videos in a folder."""
import argparse
import hashlib
import http.client
import json
import os
from pathlib import Path
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
import wave
from contextlib import contextmanager

CACHE = Path.home() / "Library/Caches/nas-subtitles"
MODELS = {
    "asr": ("ggerganov/whisper.cpp", "ggml-large-v3-turbo-q5_0.bin",
            "394221709cd5ad1f40c46e6031ca61bce88931e6e088c188294c6d5a55ffa7e2"),
    "vad": ("ggml-org/whisper-vad", "ggml-silero-v6.2.0.bin",
            "2aa269b785eeb53a82983a20501ddf7c1d9c48e33ab63a41391ac6c9f7fb6987"),
    "mt": ("tencent/HY-MT1.5-1.8B-GGUF", "HY-MT1.5-1.8B-Q4_K_M.gguf",
           "4383ac0c3c8e476de98ff979c2a3f069f8c4fb385e7860cf2d28da896cc477c7"),
}


def sha256(path):
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(chunk)
    return digest.hexdigest()


def model(key, verify=False):
    repo, name, checksum = MODELS[key]
    path = CACHE / name
    if path.is_file() and (not verify or sha256(path) == checksum):
        return path
    CACHE.mkdir(parents=True, exist_ok=True)
    print(f"下载并校验 {name}", flush=True)
    with tempfile.TemporaryDirectory(dir=CACHE) as tmp:
        part = Path(tmp) / name
        subprocess.run(["curl", "-q", "-fsSL", "--proto", "=https", "--retry", "2",
                        "--connect-timeout", "15", "-o", part,
                        f"https://huggingface.co/{repo}/resolve/main/{name}"], check=True)
        if sha256(part) != checksum:
            raise RuntimeError(f"{name} 校验失败，未使用该模型")
        part.replace(path)
    return path


# Language codes for Whisper, track tags, and the translation prompt.
LANG = {
    "zh": ("zho", "Simplified Chinese"), "ja": ("jpn", "Japanese"),
    "ko": ("kor", "Korean"), "en": ("eng", "English"),
    "fr": ("fra", "French"), "pt": ("por", "Portuguese"), "es": ("spa", "Spanish"),
    "tr": ("tur", "Turkish"), "ru": ("rus", "Russian"), "ar": ("ara", "Arabic"),
    "th": ("tha", "Thai"), "it": ("ita", "Italian"), "de": ("deu", "German"),
    "vi": ("vie", "Vietnamese"), "ms": ("msa", "Malay"), "id": ("ind", "Indonesian"),
    "tl": ("tgl", "Filipino"), "hi": ("hin", "Hindi"), "pl": ("pol", "Polish"),
    "cs": ("ces", "Czech"), "nl": ("nld", "Dutch"), "km": ("khm", "Khmer"),
    "my": ("mya", "Burmese"), "fa": ("fas", "Persian"), "gu": ("guj", "Gujarati"),
    "ur": ("urd", "Urdu"), "te": ("tel", "Telugu"), "mr": ("mar", "Marathi"),
    "he": ("heb", "Hebrew"), "bn": ("ben", "Bengali"), "ta": ("tam", "Tamil"),
    "uk": ("ukr", "Ukrainian"), "bo": ("bod", "Tibetan"), "kk": ("kaz", "Kazakh"),
}
VIDEOS = set(".mp4 .mkv .mov .avi .m4v .webm .ts .mts .m2ts .mpg .mpeg .wmv .flv .vob .ogv .3gp .rmvb".split())


def audio_track(video, source):
    info = subprocess.check_output([
        "ffprobe", "-v", "error", "-select_streams", "a", "-show_entries",
        "stream=index:stream_tags=language:stream_disposition=default", "-of", "json", video
    ], stderr=subprocess.PIPE)
    tracks = json.loads(info)["streams"]
    if not tracks:
        raise ValueError("没有音轨")
    for track in tracks:
        tag = track.get("tags", {}).get("language", "").lower().split("-")[0]
        if tag in (source, LANG[source][0]):
            return track["index"]
    return next((t["index"] for t in tracks if t["disposition"]["default"]), tracks[0]["index"])


def transcribe(video, source, asr, vad):
    with tempfile.TemporaryDirectory() as tmp:
        wav = Path(tmp) / "speech.wav"
        subprocess.run([
            "ffmpeg", "-nostdin", "-v", "error", "-xerror", "-copyts", "-start_at_zero",
            "-i", video, "-map", f"0:{audio_track(video, source)}", "-ac", "1",
            "-af", "aresample=16000:async=1:first_pts=0", "-c:a", "pcm_s16le", wav,
        ], check=True, stderr=subprocess.PIPE)
        # Built-in VAD concatenates speech, leaving token times on a compressed clock.
        # Split at long pauses ourselves. Silero's CLI reports centiseconds.
        report = subprocess.check_output([
            "whisper-vad-speech-segments", "-np", "-vm", vad, "-vsd", "1800",
            "-vp", "180", "-f", wav,
        ], text=True, stderr=subprocess.PIPE)
        spans = re.findall(r"start = ([\d.]+), end = ([\d.]+)", report)
        if not spans:
            return []
        clips = []
        with wave.open(str(wav)) as audio:
            for i, pair in enumerate(spans):
                start, end = (round(float(v) * 10) for v in pair)
                name = f"{i}.wav"
                audio.setpos(start * 16)
                with wave.open(str(Path(tmp) / name), "wb") as clip:
                    clip.setparams(audio.getparams())
                    clip.writeframes(audio.readframes((end - start) * 16))
                clips.append((name, start, end))
        wav.unlink()
        subprocess.run([
            "whisper-cli", "-m", asr, "-l", source, "-t", "6", "-ml", "200", "-ojf",
            *[name for name, _, _ in clips],
        ], cwd=tmp, check=True, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE)
        result = []
        for name, base, limit in clips:
            # A JSON token can end mid-character, so use only the segment's full text.
            data = (Path(tmp) / (name + ".json")).read_text(encoding="utf-8", errors="replace")
            for start, end, text in cues(json.loads(data)["transcription"]):
                if base + start < limit:
                    result.append((base + start, min(base + end, limit), text))
        return result


def request(sock, data=None):
    conn = http.client.HTTPConnection("localhost")
    conn.sock = socket.socket(socket.AF_UNIX)
    try:
        conn.sock.settimeout(90)
        conn.sock.connect(sock)
        if data is None:
            conn.request("GET", "/health")
        else:
            conn.request("POST", "/v1/chat/completions", json.dumps(data).encode(),
                         {"Content-Type": "application/json"})
        response = conn.getresponse()
        if response.status != 200:
            raise RuntimeError(f"本地翻译服务返回 {response.status}")
        return json.load(response)
    finally:
        conn.close()


@contextmanager
def translator(enabled):
    if not enabled:
        yield None
        return
    weights = model("mt")
    with tempfile.TemporaryDirectory(dir="/tmp") as tmp:
        sock = str(Path(tmp) / "mt.sock")
        proc = subprocess.Popen([
            "llama-server", "--offline", "--host", sock, "-m", weights, "-c", "2048",
            "-np", "1", "-t", "6", "--no-webui", "--no-slots", "--log-disable",
        ], stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        try:
            for _ in range(240):
                if proc.poll() is not None:
                    raise RuntimeError("本地 llama-server 启动失败")
                try:
                    if request(sock)["status"] == "ok":
                        break
                except (OSError, RuntimeError):
                    pass
                time.sleep(0.25)
            else:
                raise RuntimeError("本地翻译模型加载超时")
            yield sock
        finally:
            proc.terminate()
            try:
                proc.wait(5)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()


def translate(sock, text, target):
    if target in ("zh", "zh-Hant"):
        language = "简体中文" if target == "zh" else "繁体中文"
        prompt = f"将以下文本翻译为{language}，注意只需要输出翻译后的结果，不要额外解释："
    else:
        prompt = f"Translate the following segment into {LANG[target][1]}, without additional explanation."
    choice = request(sock, {
        "model": "local", "messages": [{"role": "user", "content": prompt + "\n\n" + text}],
        "temperature": 0.1, "max_tokens": 256, "stream": False,
    })["choices"][0]
    translated = " ".join(choice["message"]["content"].split())
    if not translated or choice["finish_reason"] != "stop":
        raise ValueError("翻译未完成")
    return translated



def cues(segments):
    # Use the full segment text for display and the token timings for sentence breaks.
    last = 0
    punctuation = re.compile(r"[。！？.!?]+")
    for segment in segments:
        text = segment["text"].strip()
        start = max(last, segment["offsets"]["from"])
        end = segment["offsets"]["to"]
        if not text or end <= start:
            continue
        offset = 0
        if end - start > 4000:
            marks = list(punctuation.finditer(text))
            times = [t["offsets"]["to"] for t in segment["tokens"]
                     if punctuation.search(t["text"]) and "offsets" in t]
            if len(marks) == len(times):
                for mark, stop in zip(marks, times):
                    if start + 1200 <= stop <= end - 900 and mark.end() < len(text):
                        yield start, stop, text[offset:mark.end()].strip()
                        start, offset = stop, mark.end()
        yield start, end, text[offset:].strip()
        last = end


def timestamp(ms):
    minutes, rest = divmod(ms, 60000)
    hours, minutes = divmod(minutes, 60)
    return f"{hours:02}:{minutes:02}:{rest // 1000:02},{rest % 1000:03}"


def write_srt(path, segments, sock, args):
    blocks = []
    for start, end, line in segments:
        source = " ".join(line.split())
        target = translate(sock, source, args.target) if sock else source
        body = f"{target}\n{source}" if args.mode == "bilingual" else target
        blocks.append(f"{len(blocks)+1}\n{timestamp(start)} --> {timestamp(end)}\n{body}\n")
        if len(blocks) % 100 == 0:
            print(f"  已处理 {len(blocks)} 条字幕", flush=True)
    if not blocks:
        raise ValueError("未识别到对白")
    # Only open the destination after the entire translation succeeds.
    with path.open("x", encoding="utf-8") as stream:
        stream.write("\n".join(blocks))
    return len(blocks)


def scan_error(exc):
    raise exc


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("folder", type=Path)
    parser.add_argument("--source", required=True, choices=LANG)
    parser.add_argument("--target", default="zh", choices=[*LANG, "zh-Hant"])
    parser.add_argument("--mode", choices=["target", "bilingual"], default="target")
    args = parser.parse_args()
    root = args.folder.expanduser().resolve()
    if not root.is_dir():
        parser.error("目录不可用，请检查挂载和路径")
    if args.mode == "bilingual" and args.source == args.target:
        parser.error("双语字幕需要两种不同的语言")
    suffix = args.target if args.mode == "target" else f"{args.target}-{args.source}"
    jobs = {}
    skipped = failed = done = 0
    for parent, dirs, files in os.walk(root, onerror=scan_error):
        dirs[:] = sorted(d for d in dirs if not d.startswith("."))
        for name in sorted(files):
            video = Path(parent) / name
            if name.startswith(".") or video.suffix.lower() not in VIDEOS or video.is_symlink():
                continue
            output = video.with_suffix(f".{suffix}.srt")
            if output.exists() or output.is_symlink():
                skipped += 1
            else:
                jobs.setdefault(output, []).append(video)
    print(f"待检查 {len(jobs)} 组，已有字幕跳过 {skipped} 个", flush=True)
    if not jobs:
        return 0
    for tool in ("ffmpeg", "ffprobe", "whisper-cli", "whisper-vad-speech-segments", "llama-server"):
        if not shutil.which(tool):
            parser.error(f"缺少 {tool}")
    asr, vad = model("asr"), model("vad")
    with translator(args.source != args.target) as sock:
        for index, (output, videos) in enumerate(jobs.items(), 1):
            if len(videos) > 1:
                print(f"同名视频的输出冲突，跳过 {output.relative_to(root)}", flush=True)
                failed += len(videos)
                continue
            video = videos[0]
            print(f"[{index}/{len(jobs)}] {video.relative_to(root)}", flush=True)
            try:
                segments = transcribe(video, args.source, asr, vad)
                count = write_srt(output, segments, sock, args)
                done += 1
                print(f"  写入 {output.name}，共 {count} 条", flush=True)
            except FileExistsError:
                skipped += 1
            except subprocess.CalledProcessError as exc:
                failed += 1
                error = exc.stderr if isinstance(exc.stderr, str) else exc.stderr.decode(errors="replace")
                print(f"  失败 {exc.cmd[0]}，{error[-350:]}", flush=True)
            except (OSError, ValueError, RuntimeError, http.client.HTTPException) as exc:
                failed += 1
                print(f"  失败 {exc}", flush=True)
    print(f"成功 {done}，跳过 {skipped}，失败 {failed}")
    return int(failed > 0)


if __name__ == "__main__":
    sys.exit(main())
