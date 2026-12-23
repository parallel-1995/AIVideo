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
| `model` | 字符串 | 模型 ID；Kling 填写官方模型名，旧即梦配置填写官方 `req_key`。 |
| `base_url` | 字符串 | API 地址前缀。Kling 北京区为 `https://api-beijing.klingai.com`，海外账号可改为 `https://api-singapore.klingai.com`。 |
| `env_key` | 字符串 | API Key 环境变量名；默认配置使用 `KLING_KEY`。 |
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

## Provider 适配层

图片和视频的请求协议由 `infra/providers.py` 中的注册式适配器负责。`provider = "kling"` 会选择 Kling 适配器，`provider = "jimeng"` 会选择即梦适配器。每个 `[image]`、`[video]` endpoint 都有自己的 `env_key`，请求时只读取该节指定的环境变量，因此可以同时配置不同厂商的密钥。`infra/media.py` 只处理参考图 URL、任务轮询、结果下载和本地文件，不包含厂商请求体。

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
| `provider` | `kling` | 当前图片适配器。旧即梦配置可改为 `jimeng`。 |
| `model` | `kling-image-4.0` | Kling Image 4.0 模型名。 |
| `poll_seconds` | `5` | 异步图片任务轮询间隔，单位为秒。 |
| `timeout_seconds` | `900` | 单张图片最大等待时间，单位为秒。 |
| `resolution` | `2k` | Kling 官方可选 `2k`、`4k`、`8k`。项目也接受 `720p`，但会按官方最低 `2k` 请求，因为 Kling Image 4.0 没有 720p 枚举。 |
| `aspect_ratio` | `16:9` | Kling 支持 `16:9`、`9:16`、`1:1`、`4:3`、`3:4`、`3:2`、`2:3`、`21:9` 和 `auto`。 |
| `scale` | `0.5` | Kling 图片接口不使用此字段。旧即梦 4.0/4.6 适配保留该参数，4.6 会转换成官方要求的 `1` 到 `100` 整数百分比。 |
| `force_single` | `true` | 强制只返回一张图，避免组图增加延迟和费用。 |
| `seed` | `-1` | 随机种子；使用相同正整数可提高结果复现概率。 |
| `reference_url_template` | 空 | 参考图 URL 模板，支持 `{path}` 和 `{name}`。Kling 使用 `refer_image.url`，也必须是模型服务可访问的 HTTP(S) URL。 |
| `reference_upload_url_template` | 空 | 可写的参考图上传地址模板；支持 `PUT` 预签名 URL 或 `POST multipart` 接口。配置后 `image` 阶段会自动上传本地参考图。手动 `reference-upload` 未填写此项时会尝试使用 `reference_url_template` 上传。 |
| `reference_upload_method` | `PUT` | 上传方法，可选 `PUT` 或 `POST`。 |
| `reference_upload_env_key` | 空 | 上传接口额外的 Bearer 密钥环境变量；使用预签名 URL 时通常留空。 |
| `reference_upload_auth_scheme` | `Bearer` | `reference_upload_env_key` 对应的认证方案。 |
| `reference_upload_field` | `file` | `POST` multipart 上传时的文件字段名。 |

Kling 图片接口使用 `/image-generation/kling-4.0` 提交，使用 `/tasks?task_ids=...` 查询。程序内部自动轮询并下载结果，提交后的图片任务会保存为 `image/**/base.task`，网络中断后再次运行 `image` 会续传，不会重复提交；使用 `image --force` 才会丢弃旧任务并重新提交。旧即梦配置仍使用 `/api/common/v3/submit_task_v2` 和 `/api/common/v3/get_result_v2`。

### 即梦图片 4.6 的兼容处理

4.6 使用 `jimeng_seedream46_cvtob`，支持当前项目发送的 `prompt`、`width`、`height`、`image_urls` 和 `force_single` 字段。项目会把配置中的 `scale = 0.5` 转成 4.6 接口需要的 `50`，并省略 4.0 使用的 `seed` 字段。查询图片结果时，4.6 默认使用只带 `req_key` 和 `task_id` 的 API Key 请求并读取 `binary_data_base64`。如果服务仍返回 HTTP 500 或业务码 `50500`，程序会再次使用不带 `req_json` 的查询，不会重新提交原任务。接口细节见[即梦图片生成 4.6 接口文档](https://docs.volcengine.com/docs/jimeng-ai/jimeng-ai-image-generation-46-interface-documentation?lang=zh)。

### 本地参考图

Kling 图片 4.0 的参考图输入字段是 `refer_image.url`，不是本地文件路径或 base64。旧即梦图片 4.0/4.6 使用 `image_urls`。如果分镜中的 `reference` 指向 `input/` 本地图片，需要先将这些图片放到可被模型访问的对象存储或 CDN，并配置模板，例如：

```toml
reference_url_template = "https://cdn.example.com/aivideo/{path}"
```

模板中的 `{path}` 是分镜里的相对路径，`{name}` 是文件名。参考文件仍需符合即梦限制：PNG/JPEG，最大 15MB。未配置模板时，带参考图的图片任务会明确报错，不会发送无效的本地路径。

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

如果上传服务只支持表单上传，可改为 `POST`；程序会以 `reference_upload_field` 指定的字段发送 multipart 文件。上传地址必须可写，`reference_url_template` 必须是 Kling 或即梦能够直接访问的公开 HTTP(S) URL；二者不是同一个地址时，分别配置。

## `video`

默认接入 Kling 4.0 Flash 图生视频：

```toml
[video]
provider = "kling"
model = "kling-4.0-flash"
base_url = "https://api-beijing.klingai.com"
env_key = "KLING_KEY"
auth_scheme = "Bearer"
resolution = "720p"
aspect_ratio = "16:9"
frames = 0
```

| 参数 | 默认值 | 说明 |
| --- | --- | --- |
| `provider` | `kling` | 当前视频适配器。旧即梦配置可改为 `jimeng`。 |
| `model` | `kling-4.0-flash` | Kling 4.0 Flash 模型名。 |
| `poll_seconds` | `5` | 查询任务间隔，单位为秒。 |
| `timeout_seconds` | `1800` | 单个视频最大等待时间，单位为秒。 |
| `resolution` | `720p` | Kling 4.0 Flash 官方只支持 `720p`。 |
| `aspect_ratio` | `16:9` | 可选 `21:9`、`16:9`、`4:3`、`1:1`、`3:4`、`9:16`。图生视频会结合首帧图按官方规则裁剪。 |
| `frames` | `0` | Kling 使用秒数，忽略此兼容字段并直接采用分镜的 `duration`。即梦旧适配仍使用 `121` 或 `241`。 |
| `seed` | `-1` | 随机种子。 |
| `use_reference_image` | `true` | 是否把标准底图作为首帧图发送。Kling Flash 和即梦图生视频都只发送一张首帧图。 |
| `generate_audio` | `false` | 是否优先从视频中提取原声。 |

Kling 4.0 Flash 仅支持首帧图生视频，分辨率固定为 720p，最长 20 秒。项目会把人物底图优先作为首帧，没有人物时使用环境底图。Kling 要求首帧是可公开访问的 URL，因此视频阶段复用 `image.reference_url_template` 和上传模板。未配置模板时会明确报错，不会发送本地路径或 base64。

Kling 图片阶段下载结果时会在底图旁保存 `base.url`。视频阶段优先复用这个 Kling 结果 URL，因此同一条 Kling 图片到视频流程无需再次上传。手工放入的本地底图仍需配置参考图 URL 或上传模板。

如果要对比 Kling 4.0 的全能视频接口，可以复制下面的配置并将 `model` 改为 `kling-4.0`。当前项目只实现了 Flash 的首帧图生视频协议，Kling 4.0 的多关键帧/全能视频请求体需要单独适配，不能只改模型名：

```toml
# [video]
# provider = "kling"
# model = "kling-4.0"
# base_url = "https://api-beijing.klingai.com"
# env_key = "KLING_KEY"
# auth_scheme = "Bearer"
# resolution = "720p"
```

视频默认使用异步接口，但 CLI 默认会提交后等待完成。`video --submit-only` 只提交任务；重复运行时会复用已有 `.task` 和 `.mp4`，不会重复提交。视频提交遇到网络或服务错误时不会自动重试非幂等创建请求；已经保存的 `.task` 可继续用 `video-status` 查询。需要串行等待完成时直接运行 `video`，不需要额外的 TOML 参数。`video-status --watch --download` 查询并下载，结果下载失败会自动重试 3 次，最终失败会保留 `.task` 以便续传；`video-cancel` 只停止本地后续查询，不会撤回已提交的远端任务。对仍有 `.task` 的任务使用 `video --force` 会重新提交，请谨慎使用。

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
