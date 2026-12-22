# 用故事生成分镜视频

在仓库根目录执行命令。需要 Python 3.9 或更高版本。依赖包含用于音频转换和合成的 FFmpeg，可用 `IMAGEIO_FFMPEG_EXE` 指定本地可执行文件。

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp doc/example.txt input/01.txt
export JM_KEY='your-jimeng-api-key'
python -m utils --dry-run
```

`--dry-run` 只扫描输入、估算文本分段数或校验现有分镜，写入 `log/`，不请求模型、不验证远程权限。实际生成可能产生费用。建议先只生成分镜，核对镜头数、造型和素材引用，再决定是否批量生成：

```sh
python -m utils storyboard
python -m utils image
python -m utils video --submit-only
python -m utils video-status --watch --download
python -m utils audio
```

`python -m utils` 依次执行已配置的阶段。默认图片使用即梦图片生成 4.0，视频使用即梦视频生成 3.0 Pro，二者都读取 `JM_KEY`。音频模型留空，不会自动选择替代音频模型。已有输入音频或带声视频时仍可导出 WAV。没有可用音源的镜头会提示编号，不会用静音冒充生成结果。

如果需要图生图，先在图片配置中填写 `reference_url_template`，并按需填写可写的 `reference_upload_url_template`，然后可手动上传参考图：

```sh
python -m utils reference-upload --path input/角色/阿澈.png
```

配置了上传地址后，`image` 阶段遇到分镜中的 `reference` 会自动上传本地图片，并将生成的公开 URL 作为即梦图片 4.0 的 `image_urls`。
若 `reference_url_template` 本身可写，可省略 `reference_upload_url_template`；若它只是 CDN 公开地址，则必须分别配置上传地址和公开地址。

视频按即梦的异步提交协议工作：提交成功后立即保存 `video/001.task`，任务完成后再查询并下载 MP4。`video` 默认会提交并等待完成；使用 `--submit-only` 只提交任务，之后用 `video-status` 查询。`video-status` 默认查询一次，`--watch` 持续轮询，按 `Ctrl-C` 可取消本地查询且保留 `.task` 文件；加 `--download` 会在查询到完成时下载视频。当前接入的即梦文档只提供提交和查询接口，本项目不发送远端撤回请求；`video-cancel --shot 1` 或 `video-cancel --task-id <task_id>` 只取消本地后续查询/下载，远端任务仍可能继续运行。用 `video-cancel --all` 可标记全部未完成任务。

## 文件与素材

每部作品使用一个工作目录，默认是当前目录。可用 `python -m utils --root ./作品名` 隔离不同故事的输入、成品和日志。子目录会在写入时创建。

| 路径 | 内容 |
| --- | --- |
| `input/` | 递归读取 UTF-8 的 `.txt`、`.md`，按相对路径排序，建议章节名补零。图片可用 PNG、JPEG、WebP，音频可用 WAV、MP3、AAC、FLAC、M4A、OGG。 |
| `content/storyboard.json` | 可编辑分镜，格式见 [示例](storyboard.json)。可直接将示例复制到此处，跳过语言模型。 |
| `image/characters/阿澈/base.png` | 人物标准底图。实际扩展名由返回格式决定，也可预放 `base.jpg`、`base.jpeg` 或 `base.webp`。 |
| `image/environments/塔顶/base.png` | 环境标准底图。角色和环境按名称跨镜头复用。 |
| `video/001.mp4` | 视频模型原文件，按 `shots` 数组顺序从 001 编号。 |
| `video/001.task` | 异步任务 ID。网络中断、`--submit-only` 或取消查询后保留，用 `video-status` 继续查询。 |
| `video/001.cancelled` | 本地取消标记；使用 `video --force` 可清除并重新提交。 |
| `audio/001.wav` | 独立音轨，先于合成保存，保留完整长度。 |
| `video/muxed/001.mp4` | 合成的视频副本，不改原文件。音轨过短时补静音，过长时以视频结束为准。 |
| `log/` | 每次运行一个时间戳日志，记录阶段、镜头、任务 ID 和错误。 |

文本模型看到故事和可选素材的**相对路径**，不直接读取图片或听音频。建议按内容命名，例如 `input/角色/阿澈.png`。确认分镜中 `reference` 为 `角色/阿澈.png`，生成底图时才会送入参考图。即梦图片 4.0 的参考图字段是 `image_urls`，需要在配置中设置可访问的 `image.reference_url_template`；参考图必须是 PNG/JPEG 且不超过 15MB；未设置时请把 `reference` 留空。镜头的 `audio` 可填 `音频/开场.wav` 指定成品音轨；两种引用均相对 `input/`，不用时填空字符串。分镜中的环境、人物必须已定义，单镜时长为 4–15 整秒。

## 模型配置

默认配置在 `infra/config.toml`。建议复制为 `infra/local.toml` 后修改，并用 `python -m utils --config infra/local.toml` 启动。`--root` 不改变配置文件路径。

各模态统一使用 `model`、`base_url` 和 `env_key`。`base_url` 是不含接口路径的 API 前缀；`env_key` 是环境变量名，不是密钥本身。HTTP 请求使用配置的认证方案，密钥只从进程环境读取，`env_key` 为空时不发送认证头。不要把密钥写入仓库。`AIVIDEO_TEXT_MODEL`、`AIVIDEO_IMAGE_MODEL`、`AIVIDEO_VIDEO_MODEL`、`AIVIDEO_AUDIO_MODEL` 可临时覆盖对应模型 ID。

| 配置节 | 接入方式与必要设置 |
| --- | --- |
| `text` | 默认 `gpt-6.3-astra`。`base_url` 留空时使用已登录的本机 `codex exec`，在临时目录以只读模式生成结构化分镜。填写后改为直接请求 `POST /responses`，默认读取 `OPENAI_API_KEY`。长文按 `chunk_chars` 分段，后段继承已有设定和末镜。 |
| `image` | 即梦图片生成 4.0 异步接口。提交和查询均使用 `Action=CVSync2AsyncSubmitTask/CVSync2AsyncGetResult`，`model` 是 `jimeng_t2i_v40` 这类官方 `req_key`。文本字段为 `prompt`，参考图字段为 `image_urls`，输出使用 `image_urls` 或 `binary_data_base64`；程序内部轮询并立即下载图片。配置 `reference_upload_url_template` 后会先上传本地参考图，再使用 `reference_url_template` 生成公开 URL。`resolution` 和 `aspect_ratio` 会转换为官方 `width`、`height`，默认 `2K + 16:9`。详细参数见 [配置参数说明](config.md)。 |
| `video` | 默认使用即梦 API_KEY：`base_url = "https://visual.volcengineapi.com"`、`env_key = "JM_KEY"`、`auth_scheme = "Bearer"`。提交接口为 `Action=CVSync2AsyncSubmitTask&Version=2022-08-31`，查询接口为 `Action=CVSync2AsyncGetResult&Version=2022-08-31`。`model` 不是自由显示名称，而是即梦的 `req_key`；3.0 Pro 默认是 `ti2v_v30_pro_jimeng`。请求文本使用 `prompt`，图生视频只发送一张首帧图到 `binary_data_base64`，默认优先使用第一个人物底图，没有人物时使用环境底图；`use_reference_image = false` 可强制文生视频。`frames = 0` 按镜头时长自动选择 `121`（5 秒）或 `241`（10 秒），也可直接配置这两个值；`aspect_ratio`、`resolution` 和 `seed` 也在配置中。3.0 Pro 官方不提供独立分辨率字段，输出尺寸由宽高比决定；切换到其他模型时，只有官方文档明确支持 `resolution` 才填写该字段。切换其他即梦视频版本时，将 `model` 改成该版本官方接口文档给出的 `req_key`，必要时同步调整 `frames`；如果版本使用不同请求协议，应新增 provider 适配而不是只改显示名称。 |
| `audio` | 配置 `model`、`base_url`、`voice` 和 `AUDIO_API_KEY`，使用 `POST /audio/speech` 返回 WAV。`mux = false` 时只保存独立音频。 |

分镜走 Codex CLI 或 Responses 协议。图片、视频和音频均由 `infra/media.py` 适配；图片和视频的即梦任务使用异步提交/查询协议。更换为不兼容的服务时需适配 `infra/media.py`，不能仅改模型名。

**声音选择**：指定的输入音轨优先；开启 `video.generate_audio` 时优先提取视频原声。否则用 `narration` 合成旁白。未配置语音模型或旁白为空时也会尝试提取原声。`sound` 是有声视频的环境音提示，不会当作台词朗读。合成时以所选音轨替换原音轨，不叠加混音。

## 续跑与修改

已有分镜、底图、视频和 WAV 按路径复用，不自动判断内容是否过期。视频任务提交后在 `video/` 暂存同编号 `.task` 文件，网络中断、超时或取消查询后都可运行 `python -m utils video-status --watch --download` 继续查询。合成失败不会丢失已保存的 WAV，修复后再运行 `audio` 即可。

修改原文后用 `python -m utils storyboard --force` 重新编写；手工调整分镜后用 `python -m utils --dry-run` 校验，再对受影响的阶段分别执行 `image --force`、`video --force`、`audio --force`。`--force` 会重新调用该阶段的所有模型，**不要在希望保留手工分镜时对整个流程使用 `--force`**。仅重做单镜时，先移走该编号的旧输出和失效任务文件，再运行对应阶段。
