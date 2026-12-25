# Content 分镜技能包

这些 skill 是项目内置的纯文本提示模块，不依赖额外服务或付费插件。默认全部启用，也可以在配置中选择子集，或在作品目录的 `skills/` 下放置同名 Markdown 文件覆盖默认内容。

技能按影视制作中常见的制作圣经、节拍拆分、镜头连续性、视听设计和结构化输出实践组织。它们可以和任何支持结构化 JSON 输出的文本模型一起使用。项目不会在运行时下载 GitHub 仓库，因此离线环境也能复现结果。

内置技能包括：

- `narrative-structure` 提炼目标、阻碍和情绪转折，减少流水账镜头
- `cinematic-language` 约束景别、机位、轴线和运镜，让镜头更可拍摄
- `continuity` 维护人物、场景、道具、光线和镜头状态的一致性
- `visual-prompt` 将抽象描述转换成图像与视频模型可执行的画面提示，并约束 `cover.description` 的静态封面构图
- `sound-design` 对齐环境声、动作音效、对白和声音桥
- `quality-gate` 检查目标时长、素材引用、重复镜头、封面描述和结构化输出

配置中的六项默认会自动启用。`--skills` 可以在单次运行中覆盖配置，`--skills none` 关闭额外 skill，`--skills all` 启用发现到的全部 skill。已有分镜需要加 `--force` 才会根据新的 skill 重新生成。

如需接入外部开源工作流，可以把经过审核的同名 Markdown skill 文件复制到作品目录的 `skills/`，不需要修改 Python 代码。外部内容会覆盖同 ID 的内置版本，未知 ID 会在启动时明确报错。

可作为人工审核素材的免费开源项目包括 [WonderUnit/Storyboarder](https://github.com/wonderunit/storyboarder) 的分镜制作流程、[ComfyUI](https://github.com/comfyanonymous/ComfyUI) 的可复现生成工作流，以及 [MoviePy](https://github.com/Zulko/moviepy) 的音视频处理约定。本项目只抽取适合文本分镜阶段的规则，不把这些仓库作为运行时依赖，也不会自动下载或执行第三方代码。
