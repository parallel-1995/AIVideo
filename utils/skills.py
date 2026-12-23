"""加载和组合 content 分镜生成使用的本地 skill。

Skill 是受版本控制的 Markdown 指令。它们只影响分镜文本模型的提示词，
不会在运行时下载代码，也不会改变图片、视频和音频接口。
"""

from dataclasses import dataclass
from pathlib import Path
import re
from typing import Iterable, List, Mapping, Optional


DEFAULT_SKILLS = (
    "narrative-structure",
    "cinematic-language",
    "continuity",
    "visual-prompt",
    "sound-design",
    "quality-gate",
)
_SKILL_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]*$")


@dataclass(frozen=True)
class Skill:
    id: str
    title: str
    instructions: str
    path: Path


def builtin_skill_dir() -> Path:
    return Path(__file__).resolve().parents[1] / "skills"


def _parse_skill(path: Path) -> Skill:
    text = path.read_text(encoding="utf-8-sig").strip()
    if not text:
        raise ValueError(f"skill 文件为空：{path}")
    lines = text.splitlines()
    title = path.stem
    body_start = 0
    if lines and lines[0].startswith("#"):
        title = lines[0].lstrip("#").strip() or title
        body_start = 1
    instructions = "\n".join(lines[body_start:]).strip()
    if not instructions:
        raise ValueError(f"skill 文件缺少指令正文：{path}")
    return Skill(id=path.stem, title=title, instructions=instructions, path=path)


def discover_skill_files(directories: Optional[Iterable[Path]] = None) -> Mapping[str, Skill]:
    """读取内置 skill，并让后面的目录覆盖同 ID 的内置版本。"""

    paths = [builtin_skill_dir()]
    if directories:
        paths.extend(Path(directory) for directory in directories if directory)
    catalog = {}
    for directory in paths:
        if not directory.is_dir():
            continue
        for path in sorted(directory.glob("*.md")):
            if path.name.lower() == "readme.md" or not _SKILL_ID.fullmatch(path.stem):
                continue
            catalog[path.stem] = _parse_skill(path)
    return catalog


def select_skills(skill_ids: Optional[Iterable[str]], directories: Optional[Iterable[Path]] = None) -> List[Skill]:
    """按 ID 选择 skill，支持 ``all`` 和空列表关闭全部 skill。"""

    catalog = discover_skill_files(directories)
    if isinstance(skill_ids, str):
        skill_ids = [skill_ids]
    requested = list(DEFAULT_SKILLS if skill_ids is None else skill_ids)
    if any(item.strip().lower() == "all" for item in requested):
        requested = sorted(catalog)
    requested = [item.strip() for item in requested if item.strip().lower() != "none"]
    unknown = [item for item in requested if item not in catalog]
    if unknown:
        valid = ", ".join(sorted(catalog))
        raise ValueError(f"未知分镜 skill：{', '.join(unknown)}。可选：{valid}")
    seen = set()
    selected = []
    for item in requested:
        if item in seen:
            continue
        seen.add(item)
        selected.append(catalog[item])
    return selected


def format_skill_instructions(skills: Iterable[Skill]) -> str:
    selected = list(skills)
    if not selected:
        return "\n\n本次不启用额外 skill。仍须遵守基础分镜结构和 JSON 约束。\n"
    blocks = [
        "\n\n以下是本次分镜生成启用的制作 skill。它们是执行规则，优先用于组织和检查输出。",
    ]
    for skill in selected:
        blocks.append(f"\n【skill: {skill.id}｜{skill.title}】\n{skill.instructions}")
    return "\n".join(blocks) + "\n"


def describe_skills(directories: Optional[Iterable[Path]] = None) -> List[str]:
    return [
        f"{skill.id}\t{skill.title}\t{skill.path}"
        for skill in discover_skill_files(directories).values()
    ]
