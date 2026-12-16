# 在新 Mac 上恢复字幕工具并连接绿联

恢复工具、连接共享和生成字幕可以分开做。已有技能时，从第二节开始。只需接入绿联时，直接看第三节。

## 1. 迁移技能文件

把整个 `nas-subtitles` 文件夹复制到新 Mac 的 `${CODEX_HOME:-$HOME/.codex}/skills/` 下。若用迁移包，解压后保留一层 `nas-subtitles` 目录。确认 `SKILL.md` 与 `agents/`、`scripts/`、`references/` 位于同一级。避免覆盖新机上已有的本地改动。

默认入口是 `~/.codex/skills/nas-subtitles/SKILL.md`。如果当前对话还看不到技能，打开新对话或重启 Codex。可直接说「用 $nas-subtitles 初始化这台 Mac，下载并校验模型」。不需要复制旧 Mac 的模型、账号、凭证或视频。

## 2. 一次准备好工具和模型

在新机联网时执行，可先于 NAS 挂载。以下命令按默认安装位置编写，没有 RTK 时直接从 `/bin/zsh` 开始执行。

```sh
rtk proxy /bin/zsh "${CODEX_HOME:-$HOME/.codex}/skills/nas-subtitles/scripts/setup.zsh"
```

1. 脚本检查 Python 3.9+、curl、ffmpeg、ffprobe、whisper-cli、whisper-vad-speech-segments 和 llama-server。有缺项时通过 Homebrew 安装对应的 `python`、[ffmpeg](https://formulae.brew.sh/formula/ffmpeg)、[whisper.cpp](https://formulae.brew.sh/formula/whisper.cpp) 或 [llama.cpp](https://formulae.brew.sh/formula/llama.cpp)。若尚未装 Homebrew，按 [Homebrew 官方安装说明](https://brew.sh/zh-cn/) 安装，按提示配置 shellenv 并重新打开终端，再运行上面的命令。需要系统授权时在本机完成。
2. 模型保存在 `~/Library/Caches/nas-subtitles/`。下表中的三个文件约占 1.7 GB，另留出工具安装和临时音频空间。安装脚本会逐个校验 SHA-256，只下载缺失或校验不通过的文件。下载通过校验后才替换旧文件。
3. 看到三个「校验通过」和「本地字幕环境已就绪」后即可离线听译。若网络中断，恢复网络后重跑同一命令。也可以把旧机这三个文件复制到相同缓存目录，再执行校验。若一直校验失败，核实模型文件和脚本里的哈希，保留校验步骤。

| 本地功能 | 模型文件 | 大小 |
| --- | --- | --- |
| 语音转写 | [ggml-large-v3-turbo-q5_0.bin](https://huggingface.co/ggerganov/whisper.cpp/blob/main/ggml-large-v3-turbo-q5_0.bin) | 574 MB |
| 识别说话和停顿 | [ggml-silero-v6.2.0.bin](https://huggingface.co/ggml-org/whisper-vad/blob/main/ggml-silero-v6.2.0.bin) | 0.89 MB |
| 翻译字幕 | [HY-MT1.5-1.8B-Q4_K_M.gguf](https://huggingface.co/tencent/HY-MT1.5-1.8B-GGUF/blob/main/HY-MT1.5-1.8B-Q4_K_M.gguf) | 1.13 GB |

## 3. 将绿联共享关联到访达

先确认 Mac 和 NAS 在同一局域网，或 Mac 已能通过用户的 VPN 访问该局域网。只在绿联 App 中登录成功，不能证明访达已经连接了 SMB。

1. 在绿联云打开「控制面板 → 文件服务 → SMB」，勾选「启用 SMB 服务」并应用。确认 NAS 的局域网 IP 或设备名、共享名称、目标子目录。NAS 本地账号需要能浏览视频，并能在对应目录中新建字幕。只给读取权限时无法把字幕写回。
2. 在访达按 ⌘K，输入 `smb://设备地址`，从列表选择共享。若已知共享名，可以直接输入 `smb://设备地址/共享名`。账号密码只在 macOS 登录窗口中填写，可按需存入钥匙串。不要把密码发到对话、放进 URL 或写入技能。
3. 在访达打开共享下的目标文件夹，选中它并按 ⌥⌘C 复制实际路径。挂载只建立文件访问入口，视频仍留在 NAS 上。部分同名共享会挂成 `影视-1`，以当次的实际路径为准。

举例，若共享名为「影视」，里面有「日剧/第一季」，对应关系如下。IP 和目录名均为示例。

| 位置 | 路径 |
| --- | --- |
| 绿联文件管理 | 共享文件夹 → 影视 → 日剧 → 第一季 |
| 访达连接地址 | `smb://192.168.1.100/影视` |
| 给字幕脚本的路径 | `/Volumes/影视/日剧/第一季` |

## 4. 核实路径后再运行

用用户提供的实际目录替换示例。在本机核对 `df` 的来源、挂载点和指定共享一致，检查目录能否读写。不要在对话里回显设备凭证。以下检查不创建文件。

```sh
folder="/Volumes/影视/日剧/第一季"
rtk proxy df -P "$folder"
rtk proxy /bin/zsh -c '[[ -d "$1" && -r "$1" && -x "$1" && -w "$1" ]]' _ "$folder"
```

若断开或重启后找不到目录，用访达重新连接并核对路径。不要手动创建同名空目录。若权限不足，检查共享及子目录的权限、Mac 的网络卷访问授权。目录权限检查只是初步判断，仍需以实际写入 SRT 的结果为准。

用户只要求接入时，到此结束。若用户已要求生成字幕，按 [主流程](../SKILL.md) 使用实际路径、源语言和样式继续。只指定日语时，默认生成同目录的 `片名.zh.srt`。要求中日双语时生成 `片名.zh-ja.srt`。

绿联的[共享服务说明](https://support.ugnas.com/detail/article/zh-CN/78)和[访达挂载示例](https://support.ugnas.com/detail/article/zh-CN/359)列出了对应设置和截图。
