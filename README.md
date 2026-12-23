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

## Content 分镜 skills

分镜阶段默认启用项目内置的六个制作 skills，覆盖叙事节拍、影视镜头语法、资产连续性、图像/视频提示词、声音设计和质量门。skill 是版本化的 Markdown 提示模块，不会下载外部代码，也不依赖付费服务。

默认选择来自 `infra/config.toml` 的 `[text].skills`。命令行 `--skills` 会覆盖本次运行的配置，`none` 关闭额外 skill，`all` 启用发现到的全部 skill。已有分镜需要加 `--force` 才会重新应用 skill。

查看可用 skill：

```sh
python -m utils --list-skills
```

临时选择 skill 或关闭 skill：

```sh
python -m utils storyboard --force --skills narrative-structure,continuity,quality-gate
python -m utils storyboard --skills none
```

在作品目录中创建 `skills/`，放入与内置 skill 同名的 Markdown 文件即可覆盖它。也可以使用 `--skills-dir ./my-skills` 指定目录。文件名是不带 `.md` 的 skill ID，第一行标题用于显示，其余正文作为模型规则。这样可以把经过审核的开源工作流规范整理成项目自己的 skill，而无需把第三方仓库作为运行时依赖。

可参考的免费开源工作流包括 [WonderUnit/Storyboarder](https://github.com/wonderunit/storyboarder)、[ComfyUI](https://github.com/comfyanonymous/ComfyUI) 和 [MoviePy](https://github.com/Zulko/moviepy)。项目只建议把其中适合分镜文本阶段的规则整理后纳入 skill，不会自动下载或执行第三方仓库。

如果作品放在自定义目录（例如 `cs-engineer/`），请始终从包含 `utils/` 的项目根目录执行，并在每个阶段带上同一个 `--root`：

```sh
mkdir -p cs-engineer/input
cp /path/to/story.md cs-engineer/input/story.md
python -m utils --root ./cs-engineer --dry-run
python -m utils --root ./cs-engineer storyboard
python -m utils --root ./cs-engineer image
python -m utils --root ./cs-engineer video --submit-only
python -m utils --root ./cs-engineer video-status --watch --download
```

`--root` 是作品数据目录，不是 Python 模块目录；不要先切换到 `cs-engineer/` 再直接执行 `python -m utils`。完整的自定义目录流程见[使用说明](doc/usage.md)和[文件与素材规范](doc/files-and-materials.md)。

图生图需要把本地参考图上传到可公开访问的地址：在 `infra/config.toml` 配置 `reference_url_template`，并按需配置可写的 `reference_upload_url_template` 后，可手动上传并查看 URL：

```sh
python -m utils reference-upload --path input/角色/阿澈.png
```

配置了上传地址后，`python -m utils image` 会在发送 `image_urls` 前自动上传分镜引用的本地图片。
如果 `reference_url_template` 本身就是可写的 PUT/POST 地址，可以省略 `reference_upload_url_template`；否则应分别配置上传地址和公开访问地址。

图片任务在网络中断后会保留 `image/**/base.task`，再次运行 `image` 会继续查询并下载；只有使用 `image --force` 才会放弃旧任务并重新提交。

视频查询可用 `Ctrl-C` 停止本地轮询；使用 `python -m utils video-cancel --shot 1`、`--task-id <task_id>` 或 `--all` 标记本地取消。远端任务是否继续运行由即梦服务决定。

视频默认是“提交后等待完成”的串行模式；`video --submit-only` 才是只提交异步任务。重复运行 `video --submit-only` 会复用已有的 `video/编号.task` 或 `video/编号.mp4`，不会重复提交。视频提交遇到并发限制时不会自动重试，以避免远端已接受请求时产生重复任务；结果下载失败会自动重试 3 次。不要对仍在运行的任务使用全量 `video --force`，否则会重新提交并产生新的远端任务。

## 文档

- [使用说明](doc/usage.md)：完整工作流、素材目录和视频任务命令。
- [文件与素材规范](doc/files-and-materials.md)：新增 `02.txt`、配置人物/环境、分镜名称映射和视频首帧查找规则。
- [配置参数说明](doc/config.md)：图片/视频模型、分辨率、宽高比和环境变量配置。
