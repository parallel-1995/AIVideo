import argparse
import logging
import subprocess
from datetime import datetime
from pathlib import Path
from typing import List, Optional, Set, Tuple

import httpx
from pydantic import ValidationError

from infra.config import Config
from infra.media import upload_reference_image

from .audio import audio
from .files import save
from .storyboard import Inputs, Storyboard, storyboard
from .skills import describe_skills, select_skills
from .visuals import cancel_video, download_video_task, images, video_status, videos


def _parse_skills(value):
    if value is None:
        return None
    value = value.strip()
    if not value:
        return []
    if value.lower() in {"all", "none"}:
        return [value.lower()]
    return [item.strip() for item in value.split(",") if item.strip()]


def _resolve_skills_dir(root: Path, skills_dir: Path = None):
    if skills_dir is None:
        return None
    return skills_dir if skills_dir.is_absolute() else root / skills_dir


def _select_image_assets(board: Storyboard, character_names: Optional[List[str]],
                         environment_names: Optional[List[str]], cover: bool = False) -> Optional[Set[Tuple[str, str]]]:
    """Resolve CLI asset names to storyboard asset keys."""

    character_names = character_names or []
    environment_names = environment_names or []
    if not character_names and not environment_names and not cover:
        return None
    selected = set()
    if cover:
        if board.cover is None:
            raise ValueError("当前 storyboard 没有 cover.description，请先运行 storyboard --force")
        selected.add(("cover", "cover"))
    indexes = {
        "character": {asset.name.casefold(): asset.name for asset in board.characters},
        "environment": {asset.name.casefold(): asset.name for asset in board.environments},
    }
    unknown = []
    for kind, names in (("character", character_names), ("environment", environment_names)):
        for name in names:
            key = name.strip().casefold()
            resolved = indexes[kind].get(key)
            if not resolved:
                unknown.append(f"{kind}={name}")
                continue
            selected.add((f"{kind}s", resolved))
    if unknown:
        available = ", ".join(
            [f"人物={asset.name}" for asset in board.characters]
            + [f"场景={asset.name}" for asset in board.environments]
        )
        raise ValueError(f"找不到指定的底图：{', '.join(unknown)}。可用名称：{available}")
    return selected


def run(root: Path, config: Config, stage: str, force: bool, dry_run: bool,
        submit_only: bool = False, watch: bool = False, download: bool = False,
        shot: int = None, task_id: str = None, cancel_all: bool = False,
        reference_path: Path = None, reference_name: str = None,
        skill_ids=None, skills_dir: Path = None,
        character_names: Optional[List[str]] = None,
        environment_names: Optional[List[str]] = None,
        cover: bool = False):
    if stage == "reference-upload":
        if dry_run:
            logging.info("仅检查，不上传参考图")
            return
        if reference_path is None:
            raise ValueError("reference-upload 必须使用 --path 指定本地图片")
        source = reference_path if reference_path.is_absolute() else root / reference_path
        if not source.is_file():
            raise ValueError(f"参考图不存在：{source}")
        name = reference_name
        if not name:
            try:
                name = source.relative_to(root / "input").as_posix()
            except ValueError:
                try:
                    name = source.relative_to(root).as_posix()
                except ValueError:
                    name = source.name
        url = upload_reference_image(config.image, source, name)
        print(url)
        logging.info("参考图已上传：%s -> %s", source, url)
        return
    if stage == "video-status":
        if dry_run:
            logging.info("仅检查，不查询远端视频任务")
            return
        video_status(root, config.video, watch=watch, download=download)
        return
    if stage == "video-download":
        if dry_run:
            logging.info("仅检查，不下载远端视频任务")
            return
        download_video_task(root, config.video, task_id, shot=shot)
        return
    if stage == "video-cancel":
        if dry_run:
            logging.info("仅检查，不写入本地取消标记")
            return
        cancel_video(root, shot=shot, task_id=task_id, cancel_all=cancel_all)
        return
    inputs = Inputs.scan(root / "input")
    logging.info("项目根目录：%s，输入目录：%s", root, root / "input")
    logging.info("输入：%d 个文本，%d 张图片，%d 段音频", len(inputs.texts), len(inputs.images), len(inputs.audio))
    selected_skills = None
    resolved_skills_dir = _resolve_skills_dir(root, skills_dir)
    if stage in ("run", "storyboard"):
        selected_skills = select_skills(
            config.text.skills if skill_ids is None else skill_ids,
            [resolved_skills_dir] if resolved_skills_dir else (
                [root / config.text.skill_dir] if config.text.skill_dir else []
            ),
        )
        logging.info("分镜 skill：%s", ", ".join(skill.id for skill in selected_skills) or "无")
    script = root / "content" / "storyboard.json"
    if stage in ("run", "storyboard") and (force or not script.is_file()):
        if dry_run:
            count = sum(1 for _ in inputs.chunks(config.text.chunk_chars))
            logging.info("预计分 %d 段生成分镜，模型：%s", count, config.text.model)
            return
        board = storyboard(inputs, config.text, skills=skill_ids, skills_dir=resolved_skills_dir)
        save(script, (board.model_dump_json(indent=2) + "\n").encode())
    else:
        if not script.is_file():
            raise ValueError("未找到 content/storyboard.json，请先运行 storyboard 阶段")
        logging.info("读取已有分镜：%s", script)
        board = Storyboard.model_validate_json(script.read_bytes())
        board.check(inputs)
    logging.info("分镜：%d 个角色，%d 个场景，%d 个镜头，预计 %d 秒", len(board.characters),
                 len(board.environments), len(board.shots), sum(shot.duration for shot in board.shots))
    selected_assets = _select_image_assets(board, character_names, environment_names, cover=cover)
    if selected_assets is not None:
        logging.info("只重新生成指定底图：%s", ", ".join(
            f"{group}/{name}" for group, name in sorted(selected_assets)
        ))
    if dry_run:
        return
    if stage in ("run", "image"):
        images(root, board, inputs, config.image, force, selected_assets)
    if stage == "video" or (stage == "run" and config.video.model):
        videos(root, board, config.video, force, wait=not submit_only,
               image_endpoint=config.image, selected_shot=shot)
    elif stage == "run":
        logging.warning("未配置视频模型，跳过视频生成")
    if stage in ("run", "audio"):
        missing = audio(root, board, inputs, config, force)
        if missing:
            message = f"分镜 {', '.join(missing)} 缺少音源：请提供输入音频、带声视频或配置语音模型并填写 narration"
            if stage == "audio" or config.audio.model or config.video.generate_audio:
                raise ValueError(message)
            logging.warning(message)


def main():
    parser = argparse.ArgumentParser(prog="python -m utils", description="从故事文本生成分镜、底图、分镜视频和音频")
    parser.add_argument("stage", choices=("run", "storyboard", "image", "video", "video-status",
                                           "video-download", "video-cancel", "reference-upload", "audio"),
                        nargs="?", default="run", help="默认顺序执行全部已配置阶段")
    parser.add_argument("--root", type=Path, default=Path.cwd(), help="含 input/ 的项目目录，默认当前目录")
    parser.add_argument("--config", type=Path, default=Path(__file__).resolve().parents[1] / "infra/config.toml")
    parser.add_argument("--force", action="store_true", help="重新生成所选阶段，会重新调用模型")
    parser.add_argument("--dry-run", action="store_true", help="检查输入和已有分镜，不调用模型")
    parser.add_argument("--submit-only", action="store_true", help="视频阶段只提交异步任务，不等待下载")
    parser.add_argument("--watch", action="store_true", help="video-status 持续查询直到任务结束，可用 Ctrl-C 取消查询")
    parser.add_argument("--download", action="store_true", help="video-status 查询完成后下载 MP4")
    parser.add_argument("--shot", type=int, help="video/video-cancel/video-download 指定镜头编号，例如 3")
    parser.add_argument("--task-id", help="video-cancel 使用，或 video-download 指定已有远端 task_id")
    parser.add_argument("--all", dest="cancel_all", action="store_true", help="video-cancel 取消所有本地任务查询")
    parser.add_argument("--path", type=Path, help="reference-upload 要上传的本地参考图")
    parser.add_argument("--name", help="参考图在 URL 模板中的相对名称，默认使用 --path 相对 --root 的路径")
    parser.add_argument("--skills", help="分镜 skill ID，逗号分隔；支持 all 或 none，默认使用配置")
    parser.add_argument("--skills-dir", type=Path, help="自定义分镜 skill 目录，文件名即 skill ID")
    parser.add_argument("--list-skills", action="store_true", help="列出内置和自定义分镜 skill")
    parser.add_argument("--character", action="append", default=[], metavar="NAME",
                        help="image 阶段只重新生成人物底图，可重复指定")
    parser.add_argument("--environment", action="append", default=[], metavar="NAME",
                        help="image 阶段只重新生成场景底图，可重复指定")
    parser.add_argument("--cover", action="store_true",
                        help="image 阶段只重新生成封面（可与 --character/--environment 一起使用）")
    args = parser.parse_args()
    if args.submit_only and args.stage != "video":
        parser.error("--submit-only 只能用于 video 阶段")
    if args.stage == "video-download" and not args.task_id:
        parser.error("video-download 必须使用 --task-id 指定已有任务")
    if args.stage == "reference-upload" and not args.path:
        parser.error("reference-upload 必须使用 --path 指定本地图片")
    if (args.character or args.environment) and args.stage != "image":
        parser.error("--character/--environment 只用于 image 阶段，避免 run 阶段使用未重生成的底图")
    if args.cover and args.stage != "image":
        parser.error("--cover 只用于 image 阶段")
    root = args.root.resolve()
    log_dir = root / "log"
    log_dir.mkdir(parents=True, exist_ok=True)
    log = log_dir / datetime.now().strftime("%Y%m%d-%H%M%S-%f.log")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
                        handlers=[logging.StreamHandler(), logging.FileHandler(log, encoding="utf-8")])
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.info("阶段：%s，日志：%s", args.stage, log)
    if args.list_skills:
        skills_dir = _resolve_skills_dir(root, args.skills_dir)
        for line in describe_skills([skills_dir] if skills_dir else [root / "skills"]):
            print(line)
        return 0
    try:
        config = Config.load(args.config)
        if args.dry_run:
            logging.info("仅检查，图片：%s，视频：%s，音频：%s", config.image.model,
                         config.video.model or "未配置", config.audio.model or "未配置")
        run(root, config, args.stage, args.force, args.dry_run, args.submit_only,
            args.watch, args.download, args.shot, args.task_id, args.cancel_all,
            args.path, args.name, skill_ids=_parse_skills(args.skills),
            skills_dir=args.skills_dir, character_names=args.character,
            environment_names=args.environment, cover=args.cover)
        return 0
    except ValidationError as error:
        for detail in error.errors(include_input=False):
            logging.error("配置或分镜字段 %s：%s", detail["loc"], detail["msg"])
    except httpx.HTTPError as error:
        logging.error("网络请求或下载失败：%s: %s", type(error).__name__, error)
    except subprocess.TimeoutExpired:
        logging.error("本地模型或音视频处理超时")
    except KeyboardInterrupt:
        logging.warning("已取消当前查询；未完成任务的 .task 文件已保留，可稍后用 video-status 继续")
        return 130
    except (OSError, ValueError, RuntimeError) as error:
        logging.error("%s", error)
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
