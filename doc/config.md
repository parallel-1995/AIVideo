# 配置参数说明

默认配置文件是 `infra/config.toml`。建议复制为项目自己的配置后修改：

```sh
cp infra/config.toml infra/local.toml
python -m utils --config infra/local.toml --dry-run
```

所有密钥都从环境变量读取，不要把密钥直接写入 TOML 或提交到仓库。

人物、环境、`input/02.txt` 章节和视频镜头之间的名称映射不在 TOML 中配置，统一由 `content/storyboard.json` 管理。请同时阅读[文件与素材规范](files-and-materials.md)。

## 通用参数

| 参数 | 类型 | 说明 |
| --- | --- | --- |
| `model` | 字符串 | 模型 ID，填写所选 provider 的官方模型名。 |
| `base_url` | 字符串 | API 地址前缀。Kling 北京区为 `https://api-beijing.klingai.com`，海外账号可改为 `https://api-singapore.klingai.com`。 |
| `env_key` | 字符串 | API Key 环境变量名，默认图片和视频都使用 `KLING_KEY`。 |
| `auth_scheme` | 字符串 | 认证方案；API Key 接入默认使用 `Bearer`。 |

## `text`

| 参数 | 默认值 | 说明 |
| --- | --- | --- |
| `model` | `gpt-6.3-astra` | 分镜文本模型。 |
| `base_url` | 空 | 为空时使用本机 `codex exec`；填写后请求 `POST /responses`。CLI 可使用 `codex login` 登录，也可使用 Codex 配置中的 API-key provider。 |
| `env_key` | `OPENAI_API_KEY` | 直接请求文本 API 时读取的环境变量。 |
| `chunk_chars` | `12000` | 长故事分段长度。 |
| `shot_duration_target` | `10` | 每镜目标时长，单位为整秒。生成提示词会要求模型优先使用这个时长。 |
| `shot_duration_tolerance` | `2` | 目标时长允许的上下浮动秒数。默认范围是 8–12 秒，结果会在保存前收敛到 4–15 秒的合法范围内。 |
| `skills` | 内置六项 | 分镜提示 skill ID 列表。可在命令行用 `--skills` 临时覆盖，支持 `all` 和 `none`。 |
| `skill_dir` | `skills` | 作品目录下的自定义 skill 目录。同名 Markdown 文件会覆盖内置版本，留空则不加载自定义目录。 |

内置 skill 通过 `skills/*.md` 管理，包含叙事节拍、影视镜头语法、资产连续性、图像与视频提示词、声音设计和质量门。它们是本地提示模块，运行时不拉取 GitHub 代码，因此适合离线和可复现的生成流程。需要引入外部免费开源项目中的规范时，可以把审核后的规则整理为同样格式的 Markdown，再放入 `skill_dir`，不必增加 Python 依赖。

### Codex 登录与直接 API

当 `[text].base_url` 留空时，程序会在临时目录执行 `codex exec`。官方登录方式可以先确认登录状态。

```sh
codex login status
codex login
```

如果 Codex CLI 配置了自定义 provider 和对应的 API key，`codex login status` 可能仍显示未登录，但 CLI 仍可正常调用。程序会直接执行 `codex exec`，并把实际的认证或模型权限错误写入日志，不会因为这个状态命令误判而提前终止。

如果当前环境不能使用 Codex CLI，可以填写 Responses API 地址并设置 `OPENAI_API_KEY`。程序会改用 `POST /responses`，不读取本机 Codex 登录状态。模型 ID 仍需具备对应服务的访问权限。

### 分镜时长与人工干预

skill 会影响镜头拆分和提示词表达，但不会强制视频服务的实际输出时长。之前只规定 4–15 秒时，模型可能把简单动作压缩成 5 秒。现在默认目标是 10 秒，容差为 2 秒。分镜生成提示词会传入 8–12 秒范围，模型返回后程序还会把超出范围的 `duration` 收敛到该范围。

可以在配置中调整目标和容差：

```toml
[text]
shot_duration_target = 10
shot_duration_tolerance = 2
```

也可以直接编辑 `content/storyboard.json` 中每个 `shots[].duration`。编辑后运行 `python -m utils --dry-run` 校验，随后再执行图片或视频阶段。再次运行 `storyboard --force` 会重新生成分镜并覆盖手工修改。

## Provider 适配层

图片和视频的请求协议由 `infra/providers.py` 中的注册式适配器负责。每个 `[image]`、`[video]` endpoint 都有自己的 `provider`、`model` 和 `env_key`，请求时只读取该节指定的环境变量。`infra/media.py` 只处理参考图 URL、任务轮询、结果下载和本地文件，不包含厂商请求体。

新增模型时应新增或扩展一个适配器，并在注册表中声明它支持的模型和请求路径。只修改 `model` 字符串不会自动改变协议。这样可以让不同模型分别维护认证方式、创建路径、查询路径、分辨率枚举和输出结构。

## `image`

图片默认接入 Kling Image 4.0：

```toml
[image]
provider = "kling"
model = "kling-image-4.0"
base_url = "https://api-beijing.klingai.com"
env_key = "KLING_KEY"
auth_scheme = "Bearer"
poll_seconds = 5
timeout_seconds = 900
resolution = "2k"
aspect_ratio = "16:9"
scale = 0.5
force_single = true
seed = -1
reference_url_template = ""
reference_upload_url_template = ""
reference_upload_method = "PUT"
reference_upload_env_key = ""
reference_upload_auth_scheme = "Bearer"
reference_upload_field = "file"
```

| 参数 | 默认值 | 说明 |
| --- | --- | --- |
| `provider` | `kling` | 当前图片适配器。 |
| `model` | `kling-image-4.0` | Kling Image 4.0 模型名。 |
| `poll_seconds` | `5` | 异步图片任务轮询间隔，单位为秒。 |
| `timeout_seconds` | `900` | 单张图片最大等待时间，单位为秒。 |
| `resolution` | `2k` | Kling 官方可选 `2k`、`4k`、`8k`。项目也接受 `720p`，但会按官方最低 `2k` 请求，因为 Kling Image 4.0 没有 720p 枚举。 |
| `aspect_ratio` | `16:9` | Kling 支持 `16:9`、`9:16`、`1:1`、`4:3`、`3:4`、`3:2`、`2:3`、`21:9` 和 `auto`。 |
| `scale` | `0.5` | Kling 图片接口不使用此字段，保留该参数用于兼容其他图片适配器。 |
| `force_single` | `true` | 强制只返回一张图，避免组图增加延迟和费用。 |
| `seed` | `-1` | 随机种子；使用相同正整数可提高结果复现概率。 |
| `reference_url_template` | 空 | 参考图 URL 模板，支持 `{path}` 和 `{name}`。Kling 使用 `refer_image.url`，也必须是模型服务可访问的 HTTP(S) URL。 |
| `reference_upload_url_template` | 空 | 可写的参考图上传地址模板；支持 `PUT` 预签名 URL 或 `POST multipart` 接口。配置后 `image` 阶段会自动上传本地参考图。手动 `reference-upload` 未填写此项时会尝试使用 `reference_url_template` 上传。 |
| `reference_upload_method` | `PUT` | 上传方法，可选 `PUT` 或 `POST`。 |
| `reference_upload_env_key` | 空 | 上传接口额外的 Bearer 密钥环境变量；使用预签名 URL 时通常留空。 |
| `reference_upload_auth_scheme` | `Bearer` | `reference_upload_env_key` 对应的认证方案。 |
| `reference_upload_field` | `file` | `POST` multipart 上传时的文件字段名。 |

Kling 图片接口使用 `/image-generation/kling-4.0` 提交，使用 `/tasks?task_ids=...` 查询。程序内部自动轮询并下载结果，提交后的图片任务会保存为 `image/**/base.task`，网络中断后再次运行 `image` 会续传，不会重复提交；使用 `image --force` 才会丢弃旧任务并重新提交。

### 视频封面

新生成的 `content/storyboard.json` 会包含 `cover.description`。文本模型会结合输入故事、启用的 skills 和统一画风创作一条静态主视觉描述，限定为单一视觉焦点、16:9 横版构图、主体和安全留白，并禁止标题、字幕、logo、水印及图片文字。`image` 阶段默认会根据这条描述生成封面，输出到 `image/cover/base.png`（扩展名以服务返回格式为准），并保存 `base.url` 供后续流程复用。

只重新生成封面而复用人物和场景底图：

```sh
python -m utils image --cover
```

也可以把 `--cover` 与 `--character` 或 `--environment` 一起使用。手工改写封面时编辑 `content/storyboard.json` 的 `cover.description`，然后使用 `image --cover`。旧版没有 `cover` 字段的分镜仍可运行，但图片阶段会记录日志并跳过封面，先运行 `storyboard --force` 或补充该字段即可。

### 本地参考图

Kling 图片 4.0 的参考图输入字段是 `refer_image.url`，不是本地文件路径或 base64。如果分镜中的 `reference` 指向 `input/` 本地图片，需要先将这些图片放到可被模型访问的对象存储或 CDN，并配置模板，例如：

```toml
reference_url_template = "https://cdn.example.com/aivideo/{path}"
```

模板中的 `{path}` 是分镜里的相对路径，`{name}` 是文件名。参考文件需要符合 Kling 的图片限制。未配置模板时，带参考图的图片任务会明确报错，不会发送无效的本地路径。

### 上传参考图

配置 `reference_upload_url_template` 后，可以单独上传并打印公开 URL：

```sh
python -m utils reference-upload --root . --path input/角色/阿澈.png
```

命令会按 `{path}`、`{name}` 渲染上传地址，上传成功后按 `reference_url_template` 渲染并输出公开 URL。图片阶段遇到分镜中的 `reference` 时也会自动执行同样的上传流程，再把返回的公开 URL 放入 Kling 的 `refer_image.url`。
不传 `--name` 时，命令会把 `--path` 在 `input/` 下的相对路径作为 `{path}`，与分镜中的 `reference` 保持一致；如需使用其他对象键，可显式传 `--name`。

推荐使用对象存储的预签名 `PUT` 地址：

```toml
reference_url_template = "https://cdn.example.com/aivideo/{path}"
reference_upload_url_template = "https://storage.example.com/presigned/{path}?signature=..."
reference_upload_method = "PUT"
```

如果上传服务只支持表单上传，可改为 `POST`；程序会以 `reference_upload_field` 指定的字段发送 multipart 文件。上传地址必须可写，`reference_url_template` 必须是 Kling 能够直接访问的公开 HTTP(S) URL；二者不是同一个地址时，分别配置。

## `video`

默认接入 Kling 4.0 Flash 图生视频：

```toml
[video]
provider = "kling"
model = "kling-4.0-flash"
base_url = "https://api-beijing.klingai.com"
env_key = "KLING_KEY"
auth_scheme = "Bearer"
mode = "omni"
resolution = "720p"
aspect_ratio = "16:9"
frames = 0
reference_strategy = "environment"
```

| 参数 | 默认值 | 说明 |
| --- | --- | --- |
| `provider` | `kling` | 当前视频适配器。 |
| `model` | `kling-4.0-flash` | Kling 4.0 Flash 模型名。 |
| `poll_seconds` | `5` | 查询任务间隔，单位为秒。 |
| `timeout_seconds` | `1800` | 单个视频最大等待时间，单位为秒。 |
| `mode` | `omni` | `omni` 使用 `/omni-video/kling-4.0-flash`，可发送一张首帧和多张参考图。`image-to-video` 使用旧的单首帧接口。 |
| `resolution` | `720p` | Kling 4.0 Flash 官方只支持 `720p`。 |
| `aspect_ratio` | `16:9` | 可选 `21:9`、`16:9`、`4:3`、`1:1`、`3:4`、`9:16`。图生视频会结合首帧图按官方规则裁剪。 |
| `frames` | `0` | 视频时长直接使用分镜的 `duration`，该字段保留用于兼容其他视频适配器。 |
| `seed` | `-1` | 随机种子。 |
| `use_reference_image` | `true` | 是否发送分镜引用底图。Omni 模式会把优先底图作为 `first_frame`，其余人物和场景底图作为 `refer_image`。 |
| `reference_strategy` | `environment` | 首帧选择策略。Omni 的 `environment` 优先使用当前场景底图作为首帧，并把人物底图作为参考图；`character` 使用镜头中第一个可用人物底图作为首帧；`shot` 优先使用 `image/shots/001/base.*` 等镜头专属底图。无论策略如何，视频提示词都会带上 storyboard 中的人物和环境外观设定。 |
| `generate_audio` | `false` | 是否优先从视频中提取原声。 |

Kling 4.0 Flash Omni 模式使用 `/omni-video/kling-4.0-flash`，官方接口说明见[Video Omni 文档](https://klingai.com/document-api/api/video/4-0-flash/video-omni)。分辨率固定为 720p，最长 20 秒。默认按 `reference_strategy = "environment"` 把当前场景底图作为 `first_frame`，并把镜头中的人物底图作为 `refer_image` 一起发送。`character` 会把第一个可用人物底图作为首帧，再把场景和其他人物作为参考图。`shot` 会优先把 `image/shots/001/base.*` 作为首帧，再加入当前场景和人物底图。Omni 最多接收 10 张图片，程序会在提交前检查这个限制。每张参考图都会获得 `@environment_1`、`@character_1` 等 ID，提示词会明确说明对应关系。

将 `mode` 改为 `image-to-video` 可以回退到旧的 `/image-to-video/kling-4.0-flash` 接口。旧接口只支持一张 `first_frame`，此时程序只会发送策略选出的第一张底图。无论使用哪种模式，底图都必须是 Kling 可访问的 URL，视频阶段会复用图片旁保存的 `base.url` 或 `image.reference_url_template`。

人物优先时可以这样配置。

```toml
[video]
reference_strategy = "character"
```

改动后，已有视频不会自动更新。只重做指定镜头时使用 `python -m utils video --force --shot N`，这样只会重新提交该镜头。

Kling 图片阶段下载结果时会在底图旁保存 `base.url`。视频阶段优先复用这个 Kling 结果 URL，因此同一条 Kling 图片到视频流程无需再次上传。手工放入的本地底图仍需配置参考图 URL 或上传模板。

项目不会在视频前额外拼接静态图片，也不会主动插入 1 秒停顿。首帧保持时间由 Kling Flash 的生成结果决定，提示词只会要求从第一个画面开始动作。

Kling 4.0 全能视频模型与 Flash Omni 使用不同模型 ID。当前默认接入的是 Flash Omni。如果要预留全能视频模型的对比配置，可以保留下面的注释，但它仍需要单独适配请求体：

```toml
# [video]
# provider = "kling"
# model = "kling-4.0"
# base_url = "https://api-beijing.klingai.com"
# env_key = "KLING_KEY"
# auth_scheme = "Bearer"
# resolution = "720p"
```

视频默认使用异步接口，但 CLI 默认会提交后等待完成。`video --submit-only` 只提交任务；重复运行时会复用已有 `.task` 和 `.mp4`，不会重复提交。视频提交遇到网络或服务错误时不会自动重试非幂等创建请求；已经保存的 `.task` 可继续用 `video-status` 查询。任务查询遇到 TLS EOF、连接重置等传输错误时会自动重试 3 次，结果下载失败也会自动重试 4 次。最终失败会保留 `.task` 以便续传；`video-cancel` 只停止本地后续查询，不会撤回已提交的远端任务。对仍有 `.task` 的任务使用 `video --force` 会重新提交，请谨慎使用。

## `audio`

| 参数 | 说明 |
| --- | --- |
| `model` | 语音模型 ID；为空时不调用语音合成。 |
| `base_url` | 语音 API 地址前缀。 |
| `env_key` | 语音 API 密钥环境变量名。 |
| `voice` | 声音 ID。 |
| `mux` | 是否把音轨合成到视频副本。 |

## 临时覆盖模型

以下环境变量只覆盖模型 ID，不会写回配置文件：

```sh
export AIVIDEO_TEXT_MODEL='your-text-model'
export AIVIDEO_IMAGE_MODEL='kling-image-4.0'
export AIVIDEO_VIDEO_MODEL='kling-4.0-flash'
export AIVIDEO_AUDIO_MODEL='your-audio-model'
```
