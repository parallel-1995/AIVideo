import logging
import time
from pathlib import Path
from typing import Optional, Set, Tuple

import httpx

from infra.config import Image, Video
from infra.media import (ConcurrentLimitError, download_image, download_video, image_format,
                         image_result_url, query_video_with_retry, resolve_reference_url,
                         submit_image, submit_video)

from .files import save, writing
from .storyboard import Inputs, Shot, Storyboard


def base_image(folder: Path) -> Optional[Path]:
    return next((folder / name for name in ("base.png", "base.jpeg", "base.jpg", "base.webp")
                 if (folder / name).is_file()), None)


def images(root: Path, board: Storyboard, inputs: Inputs, endpoint: Image, force: bool,
           selected_assets: Optional[Set[Tuple[str, str]]] = None) -> None:
    for group, asset in board.assets():
        asset_key = (group, asset.name)
        if selected_assets is not None and asset_key not in selected_assets:
            continue
        folder = root / "image" / group / asset.name
        previous = base_image(folder)
        task = folder / "base.task"
        regenerate = force if selected_assets is None else True
        if regenerate:
            task.unlink(missing_ok=True)
        if previous and not regenerate:
            logging.info("复用底图：%s", previous.relative_to(root))
            continue
        composition = ("单人全身角色定妆照，正面自然站姿，素色背景，清晰展示面貌与服装。"
                       if group == "characters" else "场景标准全景，无人，清晰展示空间关系、地标与光影。")
        prompt = f"{board.style}。{composition}{asset.name}：{asset.prompt}。无文字、无拼贴。"
        reference = inputs.images.get(asset.reference)
        if task.is_file() and not force:
            task_id = task.read_text(encoding="utf-8").strip()
            logging.info("续传底图任务：%s (%s)", asset.name, task_id)
        else:
            logging.info("生成底图：%s", asset.name)
            task_id = submit_image(endpoint, prompt, reference, asset.reference)
            save(task, task_id.encode())
            logging.info("已提交底图任务：%s (%s)", asset.name, task_id)
        data = download_image(endpoint, task_id)
        target = folder / f"base.{image_format(data)}"
        save(target, data)
        try:
            result_url = image_result_url(endpoint, task_id)
        except (httpx.HTTPError, RuntimeError) as error:
            logging.warning("图片任务 %s 已下载，但未能保存远端结果 URL：%s", task_id, error)
            result_url = ""
        url_sidecar = folder / "base.url"
        if result_url:
            save(url_sidecar, result_url.encode())
        else:
            url_sidecar.unlink(missing_ok=True)
        task.unlink(missing_ok=True)
        if previous and previous != target:
            previous.unlink()


def _reference(root: Path, shot: Shot) -> Optional[Path]:
    for name in shot.characters:
        image = base_image(root / "image" / "characters" / name)
        if image:
            return image
    return base_image(root / "image" / "environments" / shot.environment)


def _prompt(board: Storyboard, shot: Shot, reference: Optional[Path]) -> str:
    people = "、".join(shot.characters) if shot.characters else "无人物"
    image_hint = "首帧图中的主体保持一致。" if reference else ""
    return (f"{board.style}。人物：{people}。环境：{shot.environment}。"
            f"画面动作：{shot.visual}。镜头运动：{shot.camera}。{image_hint}"
            "保持人物外观、服装和空间关系稳定，不添加字幕、标题或水印。"
            f"环境音提示：{shot.sound}。对白或旁白内容：{shot.narration or '无'}。")


def videos(root: Path, board: Storyboard, endpoint: Video, force: bool, wait: bool = True,
           image_endpoint: Optional[Image] = None) -> None:
    for number, shot in enumerate(board.shots, 1):
        target = root / "video" / f"{number:03}.mp4"
        task = target.with_suffix(".task")
        cancelled = target.with_suffix(".cancelled")
        if cancelled.is_file() and not force:
            logging.warning("跳过已本地取消的视频任务：%s", target.name)
            continue
        reference = _reference(root, shot) if endpoint.use_reference_image else None
        people = "、".join(shot.characters) if shot.characters else "无人物"
        if reference:
            reference_label = reference.relative_to(root)
        elif endpoint.use_reference_image:
            reference_label = "无（未找到人物或环境底图）"
        else:
            reference_label = "未启用首帧"
        logging.info("镜头 %03d 映射：人物=%s，环境=%s，首帧=%s",
                     number, people, shot.environment, reference_label)
        if force:
            cancelled.unlink(missing_ok=True)
        if task.is_file() and not force:
            task_id = task.read_text(encoding="utf-8").strip()
            logging.info("复用已提交视频任务：%s -> %s", target.name, task_id)
        elif target.is_file() and not force:
            logging.info("复用视频：%s", target.name)
            continue
        else:
            reference_url = None
            if reference:
                logging.info("使用首帧：%s", reference.relative_to(root))
                if endpoint.provider == "kling":
                    sidecar = reference.with_suffix(".url")
                    if sidecar.is_file():
                        reference_url = sidecar.read_text(encoding="utf-8").strip()
                    else:
                        if image_endpoint is None:
                            raise ValueError("Kling 视频需要图片 endpoint 配置来解析首帧 URL")
                        reference_url = resolve_reference_url(
                            image_endpoint, reference, reference.relative_to(root).as_posix()
                        )
            prompt = _prompt(board, shot, reference)
            try:
                task_id = submit_video(
                    endpoint, prompt, [reference] if reference else [], shot.duration,
                    reference_url=reference_url,
                )
            except ConcurrentLimitError as error:
                logging.warning(
                    "%s 已停止继续提交。已保存的 .task 不会重复提交；当前请求没有本地 task_id，"
                    "无法确认远端是否已接受，请先核对远端任务列表，确认缺少镜头后再运行 video --submit-only。",
                    error,
                )
                return
            save(task, task_id.encode())
            logging.info("已提交异步视频任务：%s -> %s", target.name, task_id)
        if not wait:
            continue
        logging.info("等待视频：%s，任务 %s", target.name, task_id)
        with writing(target) as temporary:
            download_video(endpoint, task_id, temporary)
        task.unlink(missing_ok=True)
        logging.info("视频完成：%s", target.relative_to(root))


def video_status(root: Path, endpoint: Video, watch: bool = False, download: bool = False,
                 interval: Optional[int] = None) -> None:
    interval = interval or endpoint.poll_seconds
    tasks = sorted((root / "video").glob("*.task"))
    if not tasks:
        logging.info("没有待查询的 .task 文件")
        return
    while True:
        pending = False
        for task in tasks:
            if not task.is_file():
                continue
            target = task.with_suffix(".mp4")
            cancelled = task.with_suffix(".cancelled")
            task_id = task.read_text(encoding="utf-8").strip()
            if cancelled.is_file():
                logging.info("%s: local-cancelled (%s)", target.name, task_id)
                continue
            try:
                result = query_video_with_retry(endpoint, task_id)
            except (httpx.HTTPError, OSError, RuntimeError) as error:
                logging.error("%s 查询失败，已保留 .task，可稍后重试：%s", target.name, error)
                continue
            logging.info("%s: %s (%s)", target.name, result["status"], task_id)
            if result["status"] == "succeeded" and download:
                try:
                    with writing(target) as temporary:
                        download_video(endpoint, task_id, temporary)
                except (httpx.HTTPError, OSError, RuntimeError, TimeoutError) as error:
                    logging.error("%s 下载失败，已保留 .task，可稍后重试：%s", target.name, error)
                    continue
                task.unlink(missing_ok=True)
                logging.info("已下载：%s", target.relative_to(root))
            elif result["status"] == "pending":
                pending = True
            elif result["status"] == "failed":
                logging.error("%s 任务失败：%s", target.name, result["message"] or result["remote_status"])
        if not watch or not pending:
            return
        time.sleep(interval)


def download_video_task(root: Path, endpoint: Video, task_id: str,
                        shot: Optional[int] = None) -> None:
    """Download an existing remote task without creating a new task.

    When the task ID is present in ``video/*.task``, the matching shot number
    is used automatically. If the sidecar was removed, ``--shot`` supplies the
    local output name explicitly.
    """
    task_id = task_id.strip()
    if not task_id:
        raise ValueError("video-download 必须提供非空 --task-id")
    task_files = sorted((root / "video").glob("*.task"))
    matches = [task for task in task_files
               if task.read_text(encoding="utf-8").strip() == task_id]
    if len(matches) > 1:
        raise ValueError(f"task_id {task_id} 对应多个本地 .task，无法安全选择输出文件")
    if matches:
        task = matches[0]
        if shot is not None and task.stem != f"{shot:03}":
            raise ValueError(
                f"task_id {task_id} 对应镜头 {task.stem}，与 --shot {shot} 不一致"
            )
        target = task.with_suffix(".mp4")
    elif shot is not None:
        task = root / "video" / f"{shot:03}.task"
        if task.is_file() and task.read_text(encoding="utf-8").strip() != task_id:
            raise ValueError(f"{task} 已属于另一个 task_id，拒绝覆盖")
        target = root / "video" / f"{shot:03}.mp4"
    else:
        raise ValueError(
            f"本地 video/*.task 中找不到 task_id {task_id}；若已删除 .task，请同时提供 --shot"
        )

    logging.info("只下载已有视频任务：%s -> %s（不会重新提交）", task_id, target.name)
    target.parent.mkdir(parents=True, exist_ok=True)
    with writing(target) as temporary:
        download_video(endpoint, task_id, temporary)
    if task.is_file() and task.read_text(encoding="utf-8").strip() == task_id:
        task.unlink(missing_ok=True)
    target.with_suffix(".cancelled").unlink(missing_ok=True)
    logging.info("已重新下载视频：%s", target)


def cancel_video(root: Path, shot: Optional[int] = None, task_id: Optional[str] = None,
                 cancel_all: bool = False) -> None:
    tasks = sorted((root / "video").glob("*.task"))
    selected = []
    for task in tasks:
        current_id = task.read_text(encoding="utf-8").strip()
        current_shot = int(task.stem)
        if cancel_all or (shot is not None and current_shot == shot) or (task_id and current_id == task_id):
            selected.append((task, current_id))
    if not selected:
        raise ValueError("没有匹配的 .task；用 --shot、--task-id 或 --all 指定任务")
    for task, current_id in selected:
        marker = task.with_suffix(".cancelled")
        save(marker, current_id.encode())
        logging.warning("已本地取消查询：%s (%s)；远端任务不会因此撤回", task.name, current_id)
