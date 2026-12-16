#!/bin/zsh
# Prepare the local tools and models without opening a video or mounting a share.
set -eu
cd "${0:A:h}"
path+=("/opt/homebrew/bin" "/usr/local/bin")
missing=()
python3 -c 'import sys; sys.exit(sys.version_info < (3, 9))' 2>/dev/null || missing+=(python)
(( $+commands[ffmpeg] && $+commands[ffprobe] )) || missing+=(ffmpeg)
(( $+commands[whisper-cli] && $+commands[whisper-vad-speech-segments] )) || missing+=(whisper.cpp)
(( $+commands[llama-server] )) || missing+=(llama.cpp)

if (( ${#missing} )); then
    if ! (( $+commands[brew] )); then
        print -u2 "缺少 ${missing[*]}。请先从 https://brew.sh/ 安装 Homebrew，再重新执行。"
        exit 1
    fi
    print "通过 Homebrew 安装缺少的工具 ${missing[*]}"
    brew install "${missing[@]}"
    path=("$(brew --prefix)/bin" $path)
    rehash
fi

python3 -B - <<'PY'
import shutil
import sys

if sys.version_info < (3, 9):
    sys.exit("需要 Python 3.9 或更高版本")
from subtitles import CACHE, MODELS, model

for tool in ("curl", "ffmpeg", "ffprobe", "whisper-cli", "whisper-vad-speech-segments", "llama-server"):
    if not shutil.which(tool):
        sys.exit(f"找不到 {tool}，请检查安装情况和 PATH")
for key in MODELS:
    print("校验通过", model(key, verify=True).name, flush=True)
print("本地字幕环境已就绪，模型目录为", CACHE)
PY
