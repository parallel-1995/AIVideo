import argparse
import logging
import subprocess
from datetime import datetime
from pathlib import Path

import httpx
from pydantic import ValidationError

from infra.config import Config
from infra.media import upload_reference_image

from .audio import audio
from .files import save
from .storyboard import Inputs, Storyboard, storyboard
from .visuals import cancel_video, images, video_status, videos


def run(root: Path, config: Config, stage: str, force: bool, dry_run: bool,
        submit_only: bool = False, watch: bool = False, download: bool = False,
        shot: int = None, task_id: str = None, cancel_all: bool = False,
        reference_path: Path = None, reference_name: str = None):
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
    if stage == "video-cancel":
        if dry_run:
            logging.info("仅检查，不写入本地取消标记")
            return
        cancel_video(root, shot=shot, task_id=task_id, cancel_all=cancel_all)
        return
    inputs = Inputs.scan(root / "input")
    logging.info("项目根目录：%s，输入目录：%s", root, root / "input")
    logging.info("输入：%d 个文本，%d 张图片，%d 段音频", len(inputs.texts), len(inputs.images), len(inputs.audio))
    script = root / "content" / "storyboard.json"
    if stage in ("run", "storyboard") and (force or not script.is_file()):
        if dry_run:
            count = sum(1 for _ in inputs.chunks(config.text.chunk_chars))
            logging.info("预计分 %d 段生成分镜，模型：%s", count, config.text.model)
            return
        board = storyboard(inputs, config.text)
        save(script, (board.model_dump_json(indent=2) + "\n").encode())
    else:
        if not script.is_file():
            raise ValueError("未找到 content/storyboard.json，请先运行 storyboard 阶段")
        logging.info("读取已有分镜：%s", script)
        board = Storyboard.model_validate_json(script.read_bytes())
        board.check(inputs)
    logging.info("分镜：%d 个角色，%d 个场景，%d 个镜头，预计 %d 秒", len(board.characters),
                 len(board.environments), len(board.shots), sum(shot.duration for shot in board.shots))
    if dry_run:
        return
    if stage in ("run", "image"):
        images(root, board, inputs, config.image, force)
    if stage == "video" or (stage == "run" and config.video.model):
        videos(root, board, config.video, force, wait=not submit_only)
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
                                           "video-cancel", "reference-upload", "audio"),
                        nargs="?", default="run", help="默认顺序执行全部已配置阶段")
    parser.add_argument("--root", type=Path, default=Path.cwd(), help="含 input/ 的项目目录，默认当前目录")
    parser.add_argument("--config", type=Path, default=Path(__file__).resolve().parents[1] / "infra/config.toml")
    parser.add_argument("--force", action="store_true", help="重新生成所选阶段，会重新调用模型")
    parser.add_argument("--dry-run", action="store_true", help="检查输入和已有分镜，不调用模型")
    parser.add_argument("--submit-only", action="store_true", help="视频阶段只提交异步任务，不等待下载")
    parser.add_argument("--watch", action="store_true", help="video-status 持续查询直到任务结束，可用 Ctrl-C 取消查询")
    parser.add_argument("--download", action="store_true", help="video-status 查询完成后下载 MP4")
    parser.add_argument("--shot", type=int, help="video-cancel 取消指定编号，例如 3")
    parser.add_argument("--task-id", help="video-cancel 按即梦 task_id 取消本地查询")
    parser.add_argument("--all", dest="cancel_all", action="store_true", help="video-cancel 取消所有本地任务查询")
    parser.add_argument("--path", type=Path, help="reference-upload 要上传的本地参考图")
    parser.add_argument("--name", help="参考图在 URL 模板中的相对名称，默认使用 --path 相对 --root 的路径")
    args = parser.parse_args()
    if args.submit_only and args.stage != "video":
        parser.error("--submit-only 只能用于 video 阶段")
    if args.stage == "reference-upload" and not args.path:
        parser.error("reference-upload 必须使用 --path 指定本地图片")
    root = args.root.resolve()
    log_dir = root / "log"
    log_dir.mkdir(parents=True, exist_ok=True)
    log = log_dir / datetime.now().strftime("%Y%m%d-%H%M%S-%f.log")
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s",
                        handlers=[logging.StreamHandler(), logging.FileHandler(log, encoding="utf-8")])
    logging.getLogger("httpx").setLevel(logging.WARNING)
    logging.info("阶段：%s，日志：%s", args.stage, log)
    try:
        config = Config.load(args.config)
        if args.dry_run:
            logging.info("仅检查，图片：%s，视频：%s，音频：%s", config.image.model,
                         config.video.model or "未配置", config.audio.model or "未配置")
        run(root, config, args.stage, args.force, args.dry_run, args.submit_only,
            args.watch, args.download, args.shot, args.task_id, args.cancel_all,
            args.path, args.name)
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
