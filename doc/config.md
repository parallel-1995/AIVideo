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
| `model` | 字符串 | 模型 ID；即梦图片和视频填写官方接口文档中的 `req_key`。 |
| `base_url` | 字符串 | API 地址前缀；API Key 接入的即梦图片/视频均为 `https://openapi.cv.volces.com`。 |
| `env_key` | 字符串 | API Key 环境变量名；默认配置使用 `JM_KEY`。 |
| `auth_scheme` | 字符串 | 认证方案；API Key 接入默认使用 `Bearer`。 |

## `text`

| 参数 | 默认值 | 说明 |
| --- | --- | --- |
| `model` | `gpt-6.3-astra` | 分镜文本模型。 |
| `base_url` | 空 | 为空时使用本机 `codex exec`；填写后请求 `POST /responses`。 |
| `env_key` | `OPENAI_API_KEY` | 直接请求文本 API 时读取的环境变量。 |
| `chunk_chars` | `12000` | 长故事分段长度。 |
| `skills` | 内置六项 | 分镜提示 skill ID 列表。可在命令行用 `--skills` 临时覆盖，支持 `all` 和 `none`。 |
| `skill_dir` | `skills` | 作品目录下的自定义 skill 目录。同名 Markdown 文件会覆盖内置版本，留空则不加载自定义目录。 |

内置 skill 通过 `skills/*.md` 管理，包含叙事节拍、影视镜头语法、资产连续性、图像与视频提示词、声音设计和质量门。它们是本地提示模块，运行时不拉取 GitHub 代码，因此适合离线和可复现的生成流程。需要引入外部免费开源项目中的规范时，可以把审核后的规则整理为同样格式的 Markdown，再放入 `skill_dir`，不必增加 Python 依赖。

## `image`

图片默认接入即梦图片生成 4.0：

```toml
[image]
provider = "jimeng"
model = "jimeng_t2i_v40"
base_url = "https://openapi.cv.volces.com"
env_key = "JM_KEY"
auth_scheme = "Bearer"
poll_seconds = 5
timeout_seconds = 900
resolution = "2K"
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
| `provider` | `jimeng` | 当前图片适配器。 |
| `model` | `jimeng_t2i_v40` | 即梦图片 4.0 的 `req_key`，可按官方文档替换。 |
| `poll_seconds` | `5` | 异步图片任务轮询间隔，单位为秒。 |
| `timeout_seconds` | `900` | 单张图片最大等待时间，单位为秒。 |
| `resolution` | `2K` | 可选 `1K`、`2K`、`4K`。代码会转换为官方要求的 `width` 和 `height`。 |
| `aspect_ratio` | `16:9` | 优先使用官方推荐的 `1:1`、`4:3`、`3:2`、`16:9`、`21:9` 映射；其他宽高比需在 `1/3` 到 `3` 之间，程序会按分辨率面积计算 `width/height`。 |
| `scale` | `0.5` | 参考图影响程度，取值范围为 `0` 到 `1`。无参考图时仍按接口字段发送。 |
| `force_single` | `true` | 强制只返回一张图，避免组图增加延迟和费用。 |
| `seed` | `-1` | 随机种子；使用相同正整数可提高结果复现概率。 |
| `reference_url_template` | 空 | 参考图 URL 模板，支持 `{path}` 和 `{name}`。图片 4.0 的 `image_urls` 必须是即梦可访问的 HTTP(S) URL。 |
| `reference_upload_url_template` | 空 | 可写的参考图上传地址模板；支持 `PUT` 预签名 URL 或 `POST multipart` 接口。配置后 `image` 阶段会自动上传本地参考图。手动 `reference-upload` 未填写此项时会尝试使用 `reference_url_template` 上传。 |
| `reference_upload_method` | `PUT` | 上传方法，可选 `PUT` 或 `POST`。 |
| `reference_upload_env_key` | 空 | 上传接口额外的 Bearer 密钥环境变量；使用预签名 URL 时通常留空。 |
| `reference_upload_auth_scheme` | `Bearer` | `reference_upload_env_key` 对应的认证方案。 |
| `reference_upload_field` | `file` | `POST` multipart 上传时的文件字段名。 |

图片接口使用 `/api/common/v3/submit_task_v2` 提交，使用 `/api/common/v3/get_result_v2` 查询。程序内部自动轮询并下载结果；结果 URL 下载失败时会自动重试，并尝试从查询接口获取 base64 结果。提交后的图片任务会保存为 `image/**/base.task`，网络中断后再次运行 `image` 会续传，不会重复提交；使用 `image --force` 才会丢弃旧任务并重新提交。

### 本地参考图

即梦图片 4.0 的参考图输入字段是 `image_urls`，不是本地文件路径或视频接口使用的 `binary_data_base64`。如果分镜中的 `reference` 指向 `input/` 本地图片，需要先将这些图片放到可被即梦访问的对象存储或 CDN，并配置模板，例如：

```toml
reference_url_template = "https://cdn.example.com/aivideo/{path}"
```

模板中的 `{path}` 是分镜里的相对路径，`{name}` 是文件名。参考文件仍需符合即梦限制：PNG/JPEG，最大 15MB。未配置模板时，带参考图的图片任务会明确报错，不会发送无效的本地路径。

### 上传参考图

配置 `reference_upload_url_template` 后，可以单独上传并打印公开 URL：

```sh
python -m utils reference-upload --root . --path input/角色/阿澈.png
```

命令会按 `{path}`、`{name}` 渲染上传地址，上传成功后按 `reference_url_template` 渲染并输出公开 URL。图片阶段遇到分镜中的 `reference` 时也会自动执行同样的上传流程，再把返回的公开 URL 放入即梦的 `image_urls`。
不传 `--name` 时，命令会把 `--path` 在 `input/` 下的相对路径作为 `{path}`，与分镜中的 `reference` 保持一致；如需使用其他对象键，可显式传 `--name`。

推荐使用对象存储的预签名 `PUT` 地址：

```toml
reference_url_template = "https://cdn.example.com/aivideo/{path}"
reference_upload_url_template = "https://storage.example.com/presigned/{path}?signature=..."
reference_upload_method = "PUT"
```

如果上传服务只支持表单上传，可改为 `POST`；程序会以 `reference_upload_field` 指定的字段发送 multipart 文件。上传地址必须可写，`reference_url_template` 必须是即梦服务能够直接访问的公开 HTTP(S) URL；二者不是同一个地址时，分别配置。

## `video`

默认接入即梦视频生成 3.0 Pro：

```toml
[video]
provider = "jimeng"
model = "jimeng_ti2v_v30_pro"
base_url = "https://openapi.cv.volces.com"
env_key = "JM_KEY"
auth_scheme = "Bearer"
resolution = ""
aspect_ratio = "16:9"
frames = 0
```

| 参数 | 默认值 | 说明 |
| --- | --- | --- |
| `provider` | `jimeng` | 当前视频适配器。 |
| `model` | `jimeng_ti2v_v30_pro` | 即梦视频 3.0 Pro 的 `req_key`，切换版本时改成目标文档的值。 |
| `poll_seconds` | `5` | 查询任务间隔，单位为秒。 |
| `timeout_seconds` | `1800` | 单个视频最大等待时间，单位为秒。 |
| `resolution` | 空 | 3.0 Pro 官方没有独立的 `resolution` 请求字段，保持为空；其他模型若明确支持该字段，可填写并透传。 |
| `aspect_ratio` | `16:9` | 可选 `21:9`、`16:9`、`4:3`、`1:1`、`3:4`、`9:16`。图生视频会结合首帧图按官方规则裁剪。 |
| `frames` | `0` | `0` 按镜头时长选择 `121`（约 5 秒）或 `241`（约 10 秒），也可直接填写这两个值。 |
| `seed` | `-1` | 随机种子。 |
| `use_reference_image` | `true` | 是否把标准底图作为首帧图发送。即梦图生视频只发送一张首帧图。 |
| `generate_audio` | `false` | 是否优先从视频中提取原声。 |

3.0 Pro 的视频输出尺寸由 `aspect_ratio` 决定，官方映射为 `2176×928`（21:9）、`1920×1088`（16:9）、`1664×1248`（4:3）、`1440×1440`（1:1）、`1248×1664`（3:4）和 `1088×1920`（9:16）。因此配置中保留 `resolution` 是为了兼容其他官方模型，但不能对 3.0 Pro 强行指定未支持的分辨率字段。

视频默认使用异步接口，但 CLI 默认会提交后等待完成。`video --submit-only` 只提交任务；重复运行时会复用已有 `.task` 和 `.mp4`，不会重复提交。视频提交遇到即梦并发限制时不会自动重试，以避免非幂等请求造成重复远端任务；已经保存的 `.task` 可继续用 `video-status` 查询。需要串行等待完成时直接运行 `video`，不需要额外的 TOML 参数。`video-status --watch --download` 查询并下载，结果下载失败会自动重试 3 次，最终失败会保留 `.task` 以便续传；`video-cancel` 只停止本地后续查询，不会撤回已提交的远端任务。对仍有 `.task` 的任务使用 `video --force` 会重新提交，请谨慎使用。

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
export AIVIDEO_IMAGE_MODEL='jimeng_t2i_v40'
export AIVIDEO_VIDEO_MODEL='jimeng_ti2v_v30_pro'
export AIVIDEO_AUDIO_MODEL='your-audio-model'
```
