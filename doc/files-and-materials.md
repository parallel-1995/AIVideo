# 文件与素材规范

本文说明 `input/`、`content/storyboard.json`、`image/` 和 `video/` 之间的关系，重点回答：新增 `input/02.txt` 后，人物和环境应该怎样配置，以及视频如何找到正确的底图。

## 先记住一条规则

`02.txt` 是故事输入文件，不是人物或环境的命名空间。程序不会自动创建下面这样的目录：

```text
image/characters/02/
image/environments/02/
```

程序真正使用的是 `content/storyboard.json` 中的名称映射：

```json
{
  "characters": [
    {"name": "阿澈", "prompt": "年轻守灯人，短黑发，靛青雨衣", "reference": ""},
    {"name": "小舟", "prompt": "戴黄色雨帽的女孩，红色围巾", "reference": ""}
  ],
  "environments": [
    {"name": "塔顶", "prompt": "白塔顶层的弧形玻璃窗", "reference": ""},
    {"name": "旧码头", "prompt": "雾中的木质旧码头，系泊小船", "reference": ""}
  ],
  "cover": {
    "description": "雾海中的旧码头与举灯的小舟，暖色灯光位于画面右侧，左侧留出干净海雾空间"
  },
  "skills": ["narrative-structure", "cinematic-language", "continuity"],
  "shots": [
    {
      "duration": 10,
      "characters": ["小舟"],
      "environment": "旧码头",
      "visual": "小舟在码头边举起油灯。",
      "camera": "中景缓慢推进",
      "narration": "阿澈，你听得到吗？",
      "sound": "潮声和木板轻响",
      "audio": ""
    }
  ]
}
```

名称必须完全一致。上面的镜头会使用：

```text
image/characters/小舟/base.png
image/environments/旧码头/base.png
```

因此，**人物和环境的配置位置是分镜 JSON，不是 `input/02.txt` 的文件名**。

`skills` 是生成该文件时实际启用的 skill ID，便于复现和审稿。旧版手工分镜可以省略它。新版本镜头还可以填写 `beat`、`shot_size`、`transition` 和 `continuity`，这些字段用于记录节拍、景别、剪辑衔接和下一镜需要保持的状态，旧版镜头省略时仍可正常执行。

## 多个输入文本如何工作

### 自定义作品目录的完整命令

如果故事不放在项目根目录的 `input/`，需要用 `--root` 指定作品目录。命令要从包含 `utils/` 和 `infra/` 的项目根目录执行：

```sh
mkdir -p cs-engineer/input
cp /path/to/story.md cs-engineer/input/story.md

python -m utils --root ./cs-engineer --dry-run
python -m utils --root ./cs-engineer storyboard
python -m utils --root ./cs-engineer --dry-run
python -m utils --root ./cs-engineer image
python -m utils --root ./cs-engineer video --submit-only
python -m utils --root ./cs-engineer video-status --watch --download
```

生成的文件都在 `cs-engineer/` 下：

```text
cs-engineer/
├── input/story.md
├── content/storyboard.json
├── image/characters/
├── image/environments/
├── image/cover/
├── video/
└── log/
```

如果要使用自定义配置文件，在命令中额外添加 `--config ./infra/local.toml`。`--root` 只改变作品数据目录，不改变 Python 代码和默认配置的位置。不要切换到 `cs-engineer/` 后直接执行 `python -m utils`，因为 `utils` 模块位于项目根目录；应留在项目根目录并通过 `--root` 指定作品目录。

视频阶段有两种运行方式：

```sh
# 只提交任务，适合批量提交后统一查询；已有 .task/.mp4 不会重复提交
python -m utils --root ./cs-engineer video --submit-only

# 提交一个镜头后等待完成，再处理下一个镜头
python -m utils --root ./cs-engineer video
```

这里的“同步”是本地 CLI 的串行等待，不是把 provider 远端接口变成同步接口。任务仍然以 `video/001.task` 等文件保存远端任务 ID。任务阻塞时不要使用 `video --force`，应运行 `video-status --watch --download`；只有删除或强制覆盖 `.task` 时才会失去本地去重依据。

### 文件名和读取顺序

程序会递归读取 `input/` 下所有 UTF-8 编码的 `.txt` 和 `.md` 文件，按相对路径排序后拼接。推荐使用补零编号：

```text
input/
├── 01.txt
├── 02.txt
└── 03.txt
```

也可以按章节分目录：

```text
input/
├── 01/01.txt
├── 01/角色/阿澈.png
├── 02/02.txt
└── 02/角色/小舟.png
```

当前实现会把所有文本合并成一部连续故事。`02.txt` 不会单独生成一份分镜，也不会自动为镜头增加 `source = "02.txt"` 字段；视频编号按合并后的 `shots` 数组顺序生成。因此，如果两份文本需要完全独立的角色、环境和视频编号，建议使用两个 `--root` 项目目录，而不是放在同一个 `input/` 中。

### 新增 `02.txt` 后必须刷新分镜

如果 `content/storyboard.json` 已经存在，普通的 `storyboard` 阶段会直接读取旧分镜，不会自动发现新文本。新增或修改文本后，重新生成分镜：

```sh
python -m utils storyboard --force
```

这一步会重新调用文本模型，可能改变镜头数量、角色设定和场景设定。建议先检查结果，再执行图片和视频阶段：

```sh
python -m utils --dry-run
```

如果希望保留手工修改过的旧分镜，不要使用 `storyboard --force`。请直接编辑 `content/storyboard.json`，或者把新文本放到另一个 `--root` 中单独处理。

## 配置新人物和新环境

### 方式一：让分镜模型生成

在 `02.txt` 中直接写出角色和场景的稳定称呼，例如：

```text
新角色叫“小舟”，她一直戴黄色雨帽、红色围巾。
本章主要发生在“旧码头”，不要把它写成塔顶。
```

然后运行：

```sh
python -m utils storyboard --force
```

生成后打开 `content/storyboard.json`，确认：

- `characters` 中出现了 `小舟`，并且 `prompt` 描述正确；
- `environments` 中出现了 `旧码头`，并且 `prompt` 描述正确；
- 02 对应的镜头在 `shots` 中填写了 `characters: ["小舟"]`；
- 这些镜头的 `environment` 填写为 `旧码头`。

确认后执行：

```sh
python -m utils image
python -m utils video --submit-only
```

`image` 阶段会根据 `characters[].name` 和 `environments[].name` 自动创建目录并生成底图：

```text
image/
├── characters/
│   ├── 阿澈/base.png
│   └── 小舟/base.png
└── environments/
    ├── 塔顶/base.png
    └── 旧码头/base.png
```

已经存在的 `base.png`、`base.jpg`、`base.jpeg` 或 `base.webp` 会被复用；新增人物或环境没有旧底图时才会提交新的图片任务。

### 封面

`content/storyboard.json` 的 `cover.description` 保存封面约束和主视觉描述。它由文本模型结合输入内容、统一画风和启用的 skills 创作，也可以人工修改。描述应保持一个明确视觉焦点，适合 16:9 横版，并避免标题、字幕、logo、水印和图片文字。

执行普通 `image` 阶段时，程序会自动生成或复用：

```text
image/cover/base.png
image/cover/base.url
```

只重做封面时使用 `python -m utils image --cover`。这个筛选参数会强制重新提交封面任务，人物和环境底图继续复用。旧版 storyboard 没有 `cover` 时会跳过封面，补上 `cover.description` 后即可运行该命令。

### 方式二：手工配置，最适合需要精确映射的情况

如果不能接受模型改名或误配，直接编辑 `content/storyboard.json`。至少需要同时修改三个位置：

1. 在 `characters` 或 `environments` 中定义资产；
2. 在对应 `shots` 中用完全相同的名称引用资产；
3. 确保该资产的 `image/**/{name}/base.*` 已经存在，或让 `image` 阶段生成它。

例如，02 的镜头必须明确写成：

```json
{
  "characters": ["小舟"],
  "environment": "旧码头",
  "visual": "小舟沿着旧码头寻找油灯。"
}
```

不要只把 `02.txt` 改名为包含人物名的文件，也不要只手工创建目录；如果 `shots` 中仍写着旧名称，视频阶段仍会按照旧名称生成。

修改后先校验：

```sh
python -m utils --dry-run
```

校验会检查同类人物/环境是否重名、镜头是否引用了未定义的名称、参考图和音频是否存在、镜头时长是否在 4–15 秒范围内。生成分镜时还会按配置中的目标时长和容差将结果收敛到默认的 8–12 秒范围。

## 视频如何找到对应的人物和环境

对每一个 `shots` 项，程序按以下顺序处理：

1. 读取 `shot.characters`，把其中的所有人物名写入视频提示词；
2. 读取 `shot.environment`，把环境名写入视频提示词；
3. 如果 `video.use_reference_image = true`，按照 `video.reference_strategy` 选择首帧；默认 `environment` 使用 `shot.environment` 对应的场景底图；
4. Kling Omni 模式会继续按 `shot.characters` 顺序寻找人物底图，并把它们作为 `refer_image` 一起发送。`character` 会把第一个可用人物底图放在首帧位置，`shot` 会优先寻找 `image/shots/001/base.*` 等镜头专属首帧；
5. Kling Flash Omni 发送一张 `first_frame.url` 和最多 9 张 `refer_image`。提示词会用图片 ID 区分人物和环境。`mode = "image-to-video"` 才只发送一张首帧。Kling 图片阶段生成的底图会旁存 `base.url` 并优先复用，手工底图需要配置公开 URL 或上传模板。

例如：

```json
{
  "characters": ["阿澈", "小舟"],
  "environment": "旧码头"
}
```

程序会把 `阿澈、小舟` 都写进提示词。默认 Omni 环境策略把 `image/environments/旧码头/base.*` 作为首帧，并把 `image/characters/阿澈/base.*` 和 `image/characters/小舟/base.*` 作为参考图。使用 `character` 策略时人物底图位于首帧位置，使用 `shot` 策略时先查找 `image/shots/001/base.*` 等镜头专属底图，再加入场景和人物参考图。

提交视频时，日志会输出类似信息：

```text
镜头 006 映射：人物=小舟，环境=旧码头，参考图=environment_1=image/environments/旧码头/base.png, character_1=image/characters/小舟/base.png
```

看到这行日志即可确认视频阶段实际解析到的名称和参考图。若配置 `use_reference_image = false`，日志会显示 `参考图=未启用`，此时仅使用文字提示词。

## 名称和目录规则

- `Asset.name` 最长 64 个字符，不能包含 `/`、反斜杠、冒号、星号、问号、引号、尖括号、竖线或控制字符；
- 同一组中的人物名不能重复，环境名也不能重复，比较时忽略大小写；
- 中文名称可以直接使用，且会原样成为目录名；
- 改名会导致旧底图不再被找到。改名后应生成新底图，确认无用后再清理旧目录；
- 建议使用稳定、短且唯一的名称，例如 `小舟`、`旧码头`，不要使用会随章节变化的描述句；
- 人物和环境最好不要使用相同名称，虽然它们位于不同目录，但容易造成手工维护错误。

## 参考图和现成素材

人物或环境可以在 `input/` 中提供参考图，并在资产的 `reference` 字段中填写相对 `input/` 的路径：

```text
input/02/角色/小舟.png
```

对应 JSON：

```json
{
  "name": "小舟",
  "prompt": "戴黄色雨帽的女孩，红色围巾",
  "reference": "02/角色/小舟.png"
}
```

图片阶段会把该图片作为 Kling 的 `refer_image.url` 参考图，视频阶段使用 Kling 的 `first_frame.url`。需要公开 URL 的场景在配置中设置 `reference_url_template`，或配置上传模板后让程序先上传本地图片。详细配置见 [配置参数说明](config.md) 的“本地参考图”章节。

镜头的 `audio` 也是相对 `input/` 的路径，例如 `02/音频/开场.wav`。它只决定该镜头使用的现成音源，不决定人物或环境。

## 两种推荐项目组织方式

### 一部连续作品

适合 01、02、03 是同一部作品的不同章节：

```text
作品/
├── input/01.txt
├── input/02.txt
├── content/storyboard.json
├── image/characters/
├── image/environments/
└── video/
```

所有章节共享同一个角色和环境表。新增章节后重新生成或手工维护同一份 `storyboard.json`。

### 多部独立作品

适合 02.txt 不应复用 01.txt 的人物、环境或视频编号：

```text
作品01/input/01.txt
作品01/content/storyboard.json
作品02/input/01.txt
作品02/content/storyboard.json
```

分别执行：

```sh
python -m utils --root ./作品01 storyboard
python -m utils --root ./作品02 storyboard
```

这样每部作品拥有独立的 `content/`、`image/`、`video/` 和 `log/`，不会因为合并文本而产生跨章节映射。

## 新增章节的完整检查清单

1. 将文件命名为 `input/02.txt`，保存为 UTF-8，并确认内容非空；
2. 确认它应当与 `01.txt` 合并，还是应该使用独立 `--root`；
3. 合并作品运行 `python -m utils storyboard --force`，独立作品运行对应根目录的 `storyboard`；
4. 打开 `content/storyboard.json`，核对新增人物、环境和 `shots` 的名称引用；
5. 运行 `python -m utils --dry-run`，确认没有未定义资产；
6. 运行 `python -m utils image`，确认日志中出现新底图任务或复用信息；
7. 运行 `python -m utils video --submit-only`，确认日志中的“镜头映射”符合预期；
8. 使用 `python -m utils video-status --watch --download` 查询并下载异步视频。

