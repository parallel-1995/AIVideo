# AIVideo

用故事文本、分镜和素材生成视频。

## 快速开始

```sh
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
cp doc/example.txt input/01.txt
export JM_KEY='your-jimeng-api-key'
python -m utils --dry-run
```

默认配置接入即梦图片生成 4.0 和视频生成 3.0 Pro，使用 API Key 环境变量 `JM_KEY`。视频采用异步任务：

```sh
python -m utils storyboard
python -m utils image
python -m utils video --submit-only
python -m utils video-status --watch --download
```

图生图需要把本地参考图上传到可公开访问的地址：在 `infra/config.toml` 配置 `reference_url_template`，并按需配置可写的 `reference_upload_url_template` 后，可手动上传并查看 URL：

```sh
python -m utils reference-upload --path input/角色/阿澈.png
```

配置了上传地址后，`python -m utils image` 会在发送 `image_urls` 前自动上传分镜引用的本地图片。
如果 `reference_url_template` 本身就是可写的 PUT/POST 地址，可以省略 `reference_upload_url_template`；否则应分别配置上传地址和公开访问地址。

视频查询可用 `Ctrl-C` 停止本地轮询；使用 `python -m utils video-cancel --shot 1`、`--task-id <task_id>` 或 `--all` 标记本地取消。远端任务是否继续运行由即梦服务决定。

## 文档

- [使用说明](doc/usage.md)：完整工作流、素材目录和视频任务命令。
- [配置参数说明](doc/config.md)：图片/视频模型、分辨率、宽高比和环境变量配置。
