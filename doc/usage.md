# 用故事生成分镜视频

在仓库根目录执行命令。需要 Python 3.9 或更高版本。依赖包含用于音频转换和合成的 FFmpeg，可用 `IMAGEIO_FFMPEG_EXE` 指定本地可执行文件。

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp doc/example.txt input/01.txt
export KLING_KEY='your-kling-api-key'
python -m utils --dry-run
```

`--dry-run` 只扫描输入、估算文本分段数或校验现有分镜，写入 `log/`，不请求模型、不验证远程权限。实际生成可能产生费用。使用官方登录的本机 Codex CLI 时可先运行 `codex login status`，再只生成分镜，核对镜头数、造型和素材引用，之后决定是否批量生成。配置了 API-key provider 时以 Codex 配置和对应环境变量为准。

```sh
codex login status
python -m utils storyboard
python -m utils image
python -m utils video --submit-only
python -m utils video-status --watch --download
python -m utils audio
```

默认每个分镜目标约 10 秒，允许在 8–12 秒之间浮动。这个范围来自 `infra/config.toml` 的 `[text]` 配置，不是由某个 skill 单独决定。需要其他节奏时修改 `shot_duration_target` 和 `shot_duration_tolerance`，也可以直接编辑 `content/storyboard.json` 的 `shots[].duration`。再次运行 `storyboard --force` 会覆盖手工修改。

### 只重生成指定人物或场景底图

`image --force` 会重新处理全部人物和场景。只需要更新少数底图时，使用 `--character` 或 `--environment`，筛选出来的底图会自动强制重生成，其余底图会继续复用：

```sh
python -m utils --root ./cs-engineer image --character 陈序
python -m utils --root ./cs-engineer image --environment 豪宅客厅
python -m utils --root ./cs-engineer image \
  --character 陈序 --character 沈知夏 \
  --environment 豪宅客厅
```

参数可以重复使用，名称按 `content/storyboard.json` 中的 `characters[].name` 和 `environments[].name` 匹配，比较时忽略大小写。指定不存在的名称会在请求模型前报错。筛选参数只允许用于 `image` 阶段，完整 `run` 仍然要求整套底图保持可用。

### 生成和重做封面

分镜生成时，文本模型会根据输入内容和启用的 skills 写入 `cover.description`。这条描述限定为适合 16:9 横版的静态主视觉，包含主体、构图、光线、色彩和安全留白，不包含标题、字幕、logo、水印或图片文字。普通 `image` 阶段会在人物和环境底图之后自动生成封面，输出为 `image/cover/base.*`，已有封面会复用。

只重做封面而不重新生成其他底图：

```sh
python -m utils --root ./cs-engineer image --cover
```

也可以组合筛选参数，例如 `image --cover --character 陈序`。如需人工控制封面内容，编辑 `content/storyboard.json` 的 `cover.description` 后运行上述命令。旧分镜没有 `cover` 时会跳过封面，先补充字段或运行 `storyboard --force`。

## 分镜 skills

分镜阶段默认加载 `skills/` 中的内置模块。当前模块分别处理叙事节拍、镜头语法、连续性、画面提示词、声音设计和输出质量检查。它们只参与文本模型提示词，图片、视频和音频阶段的接口不受影响。

### 每个 skill 的作用

| skill | 主要关注点 | 生成收益 |
| --- | --- | --- |
| `narrative-structure` | 从原文提取目标、阻碍、选择和情绪转折 | 保留关键因果，让一个镜头承担一个清晰的叙事节拍，减少流水账镜头 |
| `cinematic-language` | 景别、机位、视线、180 度轴线、30 度规则和运镜动机 | 让镜头更像可拍摄的分镜，减少无理由跳轴和景别突变 |
| `continuity` | 人物外观、服装、道具、光线、空间和上一镜状态 | 建立跨镜头制作圣经，提升角色和场景的一致性 |
| `visual-prompt` | 主体、动作、构图、材质、光线和起止画面 | 把抽象形容词转换为图片和视频模型更容易执行的画面描述 |
| `sound-design` | 环境声、动作音效、声音桥、对白和现成音频引用 | 让声音与画面动作对应，避免把音效误写成台词 |
| `quality-gate` | 时长、引用、重复镜头、对白长度和 JSON 结构 | 在返回模型结果前进行自检，降低无法生成或无法执行的分镜比例 |

### 自动选择和手动选择

默认配置文件中的 `[text].skills` 会自动选择六个内置 skill。运行 `storyboard` 或首次运行 `run` 时，程序会将选中的 skill 加入文本模型提示词。已有 `content/storyboard.json` 时，普通命令会复用现有分镜，skill 不会改写它。修改 skill 选择后需要使用 `--force` 重新生成分镜。

```sh
# 使用配置中的默认六项
python -m utils storyboard --force

# 本次只使用指定的三项，覆盖配置文件
python -m utils storyboard --force \
  --skills narrative-structure,continuity,quality-gate

# 本次关闭额外 skill，只保留基础导演提示词
python -m utils storyboard --force --skills none

# 使用内置和自定义目录中发现的全部 skill
python -m utils storyboard --force --skills all
```

配置文件中的 `skills` 是长期默认值。将它设为空数组可以关闭默认 skill，也可以写入自定义 ID。命令行的 `--skills` 优先级更高，只影响当前命令。`--skills-dir` 只改变发现 skill 的目录，不会自动启用其中新增的 ID。作品目录的 `skills/` 中如果存在与内置 skill 同名的文件，会自动覆盖该 skill 的正文。

生成后的 `content/storyboard.json` 顶层 `skills` 字段会保存本次真正启用的 ID，方便复盘和复现。

列出 skill：

```sh
python -m utils --list-skills
```

一次生成中临时选择 skill：

```sh
python -m utils --root ./cs-engineer storyboard --force \
  --skills narrative-structure,cinematic-language,continuity,quality-gate
```

`--skills all` 会启用发现到的全部 skill，`--skills none` 会关闭额外 skill。默认选择来自 `infra/config.toml` 的 `[text].skills`。作品目录中的 `skills/` 会覆盖同 ID 的内置 Markdown 文件，也可以用 `--skills-dir` 指向另一个经过审核的 skill 目录。未知 ID 会在请求模型前报错，避免静默使用错误的规则。

## 自定义作品目录

`--root` 指定一部作品的工作目录。程序会在该目录下读取 `input/`，并写入 `content/`、`image/`、`video/`、`audio/` 和 `log/`。命令应从包含 `utils/` 和 `infra/` 的项目根目录执行；建议在每个阶段重复使用同一个 `--root`。

例如，已经有以下文件：

```text
项目根目录/
├── utils/
├── infra/
└── cs-engineer/
    └── input/
        └── story.md
```

完整流程如下：

```sh
# 1. 先确认输入和配置，不调用模型
python -m utils --root ./cs-engineer --dry-run

# 2. 根据 cs-engineer/input/story.md 生成分镜
python -m utils --root ./cs-engineer storyboard

# 3. 检查并按需编辑生成的分镜
$EDITOR ./cs-engineer/content/storyboard.json
python -m utils --root ./cs-engineer --dry-run

# 4. 生成或续传人物、环境底图
python -m utils --root ./cs-engineer image

# 5. 提交异步视频任务，不等待下载
python -m utils --root ./cs-engineer video --submit-only

# 6. 查询并下载已完成的视频
python -m utils --root ./cs-engineer video-status --watch --download

# 只根据已有 task_id 下载，不重新提交生成任务
python -m utils --root ./cs-engineer video-download --task-id 964629640550031649

# 7. 可选：生成音频或合成音轨
python -m utils --root ./cs-engineer audio
```

如果需要指定自定义配置文件，将 `--config` 一起传入；配置路径相对于当前执行命令的目录：

```sh
python -m utils --root ./cs-engineer --config ./infra/local.toml storyboard
```

`--root` 可以写在阶段名前或后面，例如下面两种写法等价：

```sh
python -m utils --root ./cs-engineer storyboard
python -m utils storyboard --root ./cs-engineer
```

不要只执行 `python -m utils storyboard`，否则程序会扫描当前目录的 `input/`，而不是 `cs-engineer/input/`。日志中的“项目根目录”和“输入目录”会显示程序实际扫描的位置。

`python -m utils` 依次执行已配置的阶段。默认图片和视频都使用 Kling，并读取 `KLING_KEY`。音频模型留空，不会自动选择替代音频模型。已有输入音频或带声视频时仍可导出 WAV。没有可用音源的镜头会提示编号，不会用静音冒充生成结果。

如果需要图生图，先在图片配置中填写 `reference_url_template`，并按需填写可写的 `reference_upload_url_template`，然后可手动上传参考图：

```sh
python -m utils reference-upload --path input/角色/阿澈.png
```

配置了上传地址后，`image` 阶段遇到分镜中的 `reference` 会自动上传本地图片，并将生成的公开 URL 作为 Kling 的 `refer_image.url`。视频阶段会复用该公开 URL 作为 Kling Flash 的 `first_frame.url`。
若 `reference_url_template` 本身可写，可省略 `reference_upload_url_template`；若它只是 CDN 公开地址，则必须分别配置上传地址和公开地址。

视频按 provider 的异步提交协议工作：提交成功后立即保存 `video/001.task`，任务完成后再查询并下载 MP4。`video` 默认会提交并等待完成；使用 `--submit-only` 只提交任务，之后用 `video-status` 查询。视频提交不会自动重试非幂等创建请求，避免远端已接受请求时产生重复任务；已经取得 `task_id` 的任务会保存在 `.task` 中。`video-status` 默认查询一次，`--watch` 持续轮询，按 `Ctrl-C` 可取消本地查询且保留 `.task` 文件；任务查询遇到 TLS EOF 或连接重置时自动重试 3 次，加 `--download` 后结果下载失败也会自动重试 4 次。最终失败仍保留 `.task`。本项目不发送远端撤回请求；`video-cancel --shot 1` 或 `video-cancel --task-id <task_id>` 只取消本地后续查询/下载，远端任务仍可能继续运行。用 `video-cancel --all` 可标记全部未完成任务。

### 视频任务的重复提交与同步模式

程序用同编号文件判断任务是否已经提交：

| 本地文件 | 普通 `video --submit-only` 的行为 |
| --- | --- |
| `video/001.mp4` | 直接复用，不重新提交。 |
| `video/001.task` | 读取其中的远端 `task_id`，不重新提交；需要用 `video-status` 查询状态。 |
| 两者都不存在 | 提交新的异步视频任务，并保存 `video/001.task`。 |

因此，如果某个远端任务仍在排队或生成中，下次运行完整的 `video --submit-only` 不会重复执行该镜头，只会跳过已有 `.task`，继续尝试提交后面的镜头。并发限制导致本次提前结束时，已经取得 `task_id` 的任务会因为 `.task` 文件被保留而安全续跑；没有取得 `task_id` 的当前请求则无法从本地判断远端是否已接受，不能根据一条 warning 直接重复提交。

以下情况会有重复提交风险：

- 对仍有 `.task` 的项目运行 `video --force`；`--force` 会忽略已有任务并重新提交；
- 手动删除了仍在远端运行的 `.task` 文件；
- 提交成功后程序在保存 `.task` 之前被强制终止，这种极小的异常窗口可能导致下一次无法识别旧任务。

如果任务只是阻塞，建议先查询而不是强制重提：

```sh
python -m utils --root ./cs-engineer video-status
python -m utils --root ./cs-engineer video-status --watch --download
```

修改首帧策略后，如果只想重做某个镜头，可用 `video --force --shot N`，只会重新提交该镜头，不会重做整部视频：

```sh
python -m utils --root ./cs-engineer video --force --shot 4
```

如果视频生成任务已经成功，但本地下载因网络中断失败，可以使用 `video-download` 单独重试下载。程序会优先从 `video/*.task` 找到对应镜头，成功后删除该 `.task`。这个阶段只查询和下载已有任务，不会调用视频创建接口。如果 `.task` 已被删除，需要额外提供镜头编号来确定输出文件：

```sh
python -m utils --root ./cs-engineer video-download \
  --task-id 964629640550031649 --shot 3
```

如果远端任务本身状态是 `failed`，服务端不会提供可下载的视频，重新下载无法恢复该任务。此时才需要重新生成，并且应明确使用 `video --force`。

当前没有单独的同步 API。视频接口以异步任务工作，CLI 通过等待方式实现串行提交：不加 `--submit-only` 即可逐镜头提交并等待下载完成，前一个镜头完成后才处理下一个镜头。下载失败会自动重试，重试耗尽时 `.task` 会保留，重新运行普通 `video` 可继续下载，不会重新提交：

```sh
python -m utils --root ./cs-engineer video
```

它会复用已有 `.task` 并继续等待，也会复用已有 `.mp4`；只有没有本地任务或成品时才提交新任务。等待间隔和最长等待时间由 `video.poll_seconds`、`video.timeout_seconds` 配置。

## 文件与素材

每部作品使用一个工作目录，默认是当前目录。可用 `python -m utils --root ./作品名` 隔离不同故事的输入、成品和日志。子目录会在写入时创建。

文件和素材的详细命名、映射、章节拆分及排错规则见[文件与素材规范](files-and-materials.md)。特别注意：`input/02.txt` 不会自动成为 `image/characters/02/` 或 `image/environments/02/`；人物和环境目录名来自 `content/storyboard.json` 中的 `name`，视频镜头通过 `shots[].characters` 和 `shots[].environment` 精确引用这些名称。

| 路径 | 内容 |
| --- | --- |
| `input/` | 递归读取 UTF-8 的 `.txt`、`.md`，按相对路径排序，建议章节名补零。图片可用 PNG、JPEG、WebP，音频可用 WAV、MP3、AAC、FLAC、M4A、OGG。 |
| `content/storyboard.json` | 可编辑分镜，格式见 [示例](storyboard.json)。可直接将示例复制到此处，跳过语言模型。 |
| `image/characters/阿澈/base.png` | 人物标准底图。实际扩展名由返回格式决定，也可预放 `base.jpg`、`base.jpeg` 或 `base.webp`。 |
| `image/environments/塔顶/base.png` | 环境标准底图。角色和环境按名称跨镜头复用。 |
| `image/cover/base.png` | 根据 `cover.description` 生成的视频封面。实际扩展名由返回格式决定，旁边可能有 `base.url` 和未完成任务的 `base.task`。 |
| `video/001.mp4` | 视频模型原文件，按 `shots` 数组顺序从 001 编号。 |
| `video/001.task` | 异步任务 ID。网络中断、`--submit-only` 或取消查询后保留，用 `video-status` 继续查询。 |
| `video/001.cancelled` | 本地取消标记；使用 `video --force` 可清除并重新提交。 |
| `audio/001.wav` | 独立音轨，先于合成保存，保留完整长度。 |
| `video/muxed/001.mp4` | 合成的视频副本，不改原文件。音轨过短时补静音，过长时以视频结束为准。 |
| `log/` | 每次运行一个时间戳日志，记录阶段、镜头、任务 ID 和错误。 |

文本模型看到故事和可选素材的**相对路径**，不直接读取图片或听音频。建议按内容命名，例如 `input/角色/阿澈.png`。确认分镜中 `reference` 为 `角色/阿澈.png`，生成底图时才会送入参考图。Kling 图片使用 `refer_image.url`，需要在配置中设置可访问的 `image.reference_url_template`。参考图必须符合 Kling 的图片限制；未设置时请把 `reference` 留空。镜头的 `audio` 可填 `音频/开场.wav` 指定成品音轨；两种引用均相对 `input/`，不用时填空字符串。分镜中的环境、人物必须已定义，单镜时长为 4–15 整秒。

视频提交日志会输出每个镜头解析到的人物、环境和参考图路径，例如 `镜头 006 映射：人物=小舟，环境=旧码头，参考图=environment_1=image/environments/旧码头/base.png, character_1=image/characters/小舟/base.png`。默认 `video.mode = "omni"` 把场景底图作为首帧，把镜头中的人物底图作为参考图一起发送。`character` 会把人物底图放在首帧位置，`shot` 则优先使用镜头专属首帧。Omni 最多接收 10 张图片，提示词会用 `@environment_1` 和 `@character_1` 等 ID 指向对应图片。设置 `video.mode = "image-to-video"` 才会回退到只发送一张首帧的旧接口。`video.use_reference_image = false` 时不发送底图。

## 模型配置

默认配置在 `infra/config.toml`。建议复制为 `infra/local.toml` 后修改，并用 `python -m utils --config infra/local.toml` 启动。`--root` 不改变配置文件路径。

各模态统一使用 `model`、`base_url` 和 `env_key`。`base_url` 是不含接口路径的 API 前缀；`env_key` 是环境变量名，不是密钥本身。HTTP 请求使用配置的认证方案，密钥只从进程环境读取，`env_key` 为空时不发送认证头。不要把密钥写入仓库。`AIVIDEO_TEXT_MODEL`、`AIVIDEO_IMAGE_MODEL`、`AIVIDEO_VIDEO_MODEL`、`AIVIDEO_AUDIO_MODEL` 可临时覆盖对应模型 ID。

| 配置节 | 接入方式与必要设置 |
| --- | --- |
| `text` | 默认 `gpt-6.3-astra`。`base_url` 留空时使用已登录的本机 `codex exec`，在临时目录以只读模式生成结构化分镜。填写后改为直接请求 `POST /responses`，默认读取 `OPENAI_API_KEY`。长文按 `chunk_chars` 分段，后段继承已有设定和末镜。 |
| `image` | 默认使用 Kling Image 4.0，创建任务使用 `/image-generation/kling-4.0`，查询使用 `/tasks?task_ids=...`。请求体使用 `contents.prompt`、可选的 `refer_image.url` 和 `settings`。官方最低分辨率为 `2k`，没有 720p 图片枚举。配置 `reference_upload_url_template` 后会先上传本地参考图，再使用 `reference_url_template` 生成公开 URL。提交后的任务保存在 `image/**/base.task`，再次运行 `image` 会续传，`image --force` 才重新提交。详细参数见 [配置参数说明](config.md)。 |
| `video` | 默认使用 Kling 4.0 Flash Omni，创建任务使用 `/omni-video/kling-4.0-flash`，查询使用 `/tasks?task_ids=...`。Omni 支持场景首帧和人物参考图，图片总数最多 10 张，分辨率固定为 `720p`，时长直接使用分镜的秒数，最长 20 秒。图片 URL 必须能被 Kling 访问，程序会复用图片配置中的上传和公开 URL 模板。`video --submit-only` 只提交任务，之后用 `video-status --watch --download` 查询和下载。 |
| `audio` | 配置 `model`、`base_url`、`voice` 和 `AUDIO_API_KEY`，使用 `POST /audio/speech` 返回 WAV。`mux = false` 时只保存独立音频。 |

分镜走 Codex CLI 或 Responses 协议。图片和视频任务由 `infra/providers.py` 中注册的 provider 适配器负责协议和认证，`infra/media.py` 只负责素材 URL、轮询和下载。更换为不兼容的服务时新增并注册适配器，不能只改模型名。

**声音选择**：指定的输入音轨优先；开启 `video.generate_audio` 时优先提取视频原声。否则用 `narration` 合成旁白。未配置语音模型或旁白为空时也会尝试提取原声。`sound` 是有声视频的环境音提示，不会当作台词朗读。合成时以所选音轨替换原音轨，不叠加混音。

## 续跑与修改

已有分镜、底图、视频和 WAV 按路径复用，不自动判断内容是否过期。视频任务提交后在 `video/` 暂存同编号 `.task` 文件，网络中断、超时或取消查询后都可运行 `python -m utils video-status --watch --download` 继续查询。除非明确要重新生成，否则不要对存在 `.task` 的视频运行 `video --force`。合成失败不会丢失已保存的 WAV，修复后再运行 `audio` 即可。

修改原文后用 `python -m utils storyboard --force` 重新编写；手工调整分镜后用 `python -m utils --dry-run` 校验，再对受影响的阶段分别执行 `image --force`、`video --force`、`audio --force`。`--force` 会重新调用该阶段的所有模型，**不要在希望保留手工分镜时对整个流程使用 `--force`**。仅重做单镜时，先移走该编号的旧输出和失效任务文件，再运行对应阶段。
