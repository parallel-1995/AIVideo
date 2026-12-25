import logging
import time
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Set, Tuple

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


@dataclass(frozen=True)
class ReferenceImage:
    path: Path
    id: str
    label: str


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
    if selected_assets is None or ("cover", "cover") in selected_assets:
        _cover_image(root, board, endpoint, force or selected_assets is not None)


def _cover_image(root: Path, board: Storyboard, endpoint: Image, force: bool) -> None:
    """Generate the storyboard-defined static cover into ``image/cover``."""
    if board.cover is None:
        logging.info("分镜没有 cover.description，跳过封面生成")
        return
    folder = root / "image" / "cover"
    previous = base_image(folder)
    task = folder / "base.task"
    if force:
        task.unlink(missing_ok=True)
    if previous and not force:
        logging.info("复用封面：%s", previous.relative_to(root))
        return
    prompt = (
        f"{board.style}。视频封面静态主视觉：{board.cover.description}。"
        "构图适合 16:9 横版，主体清晰，保留安全留白。只生成画面，不生成标题、字幕、logo、水印或文字。"
    )
    if task.is_file() and not force:
        task_id = task.read_text(encoding="utf-8").strip()
        logging.info("续传封面任务：%s", task_id)
    else:
        logging.info("生成封面")
        task_id = submit_image(endpoint, prompt)
        save(task, task_id.encode())
        logging.info("已提交封面任务：%s", task_id)
    data = download_image(endpoint, task_id)
    target = folder / f"base.{image_format(data)}"
    save(target, data)
    try:
        result_url = image_result_url(endpoint, task_id)
    except (httpx.HTTPError, RuntimeError) as error:
        logging.warning("封面任务 %s 已下载，但未能保存远端结果 URL：%s", task_id, error)
        result_url = ""
    url_sidecar = folder / "base.url"
    if result_url:
        save(url_sidecar, result_url.encode())
    else:
        url_sidecar.unlink(missing_ok=True)
    task.unlink(missing_ok=True)
    if previous and previous != target:
        previous.unlink()


def _reference_images(root: Path, shot: Shot, number: int,
                      strategy: str = "environment", multiple: bool = True) -> List[ReferenceImage]:
    """Collect a preferred first frame and, for Omni, all shot assets.

    The first returned item is sent as ``first_frame``. The remaining items
    become ``refer_image`` inputs for Kling Omni. This keeps the old strategy
    choice while allowing the model to see both the scene and every character
    image mentioned by the shot.
    """
    candidates = []

    def add(path: Optional[Path], image_id: str, label: str) -> None:
        if path and path not in {item.path for item in candidates}:
            candidates.append(ReferenceImage(path, image_id, label))

    if strategy == "shot":
        add(base_image(root / "image" / "shots" / f"{number:03}"),
            "shot_frame", "镜头专属首帧")
    if strategy == "character":
        for index, name in enumerate(shot.characters, 1):
            add(base_image(root / "image" / "characters" / name),
                f"character_{index}", f"人物{name}")
        add(base_image(root / "image" / "environments" / shot.environment),
            "environment_1", f"场景{shot.environment}")
    else:
        add(base_image(root / "image" / "environments" / shot.environment),
            "environment_1", f"场景{shot.environment}")
        for index, name in enumerate(shot.characters, 1):
            add(base_image(root / "image" / "characters" / name),
                f"character_{index}", f"人物{name}")
    return candidates if multiple else candidates[:1]


def _reference(root: Path, shot: Shot, number: int,
               strategy: str = "environment") -> Optional[Path]:
    """Return the preferred single reference for legacy callers."""
    references = _reference_images(root, shot, number, strategy, multiple=False)
    return references[0].path if references else None


def _prompt(board: Storyboard, shot: Shot, reference: Optional[Path],
            reference_images: Optional[List[ReferenceImage]] = None) -> str:
    people = "、".join(shot.characters) if shot.characters else "无人物"
    character_assets = {asset.name: asset.prompt for asset in board.characters}
    character_details = "；".join(
        f"{name}：{character_assets[name]}"
        for name in shot.characters if name in character_assets
    ) or "无"
    environment_assets = {asset.name: asset.prompt for asset in board.environments}
    environment_detail = environment_assets.get(shot.environment, "")
    image_hint = ("首帧图只作为起始状态，从第一个画面立即开始动作，不要把首帧静止延长；"
                  "保持首帧中的主体外观和空间关系。" if reference else "")
    if reference_images and len(reference_images) > 1:
        image_hint += "参考图对应关系：" + "；".join(
            f"@{item.id}为{item.label}" for item in reference_images
        ) + "。请结合这些参考图保持人物外观和场景布局一致。"
    return (f"{board.style}。人物：{people}。人物外观设定：{character_details}。"
            f"环境：{shot.environment}。环境设定：{environment_detail}。"
            f"画面动作：{shot.visual}。镜头运动：{shot.camera}。{image_hint}"
            "保持人物外观、服装和空间关系稳定，不添加字幕、标题或水印。"
            f"环境音提示：{shot.sound}。对白或旁白内容：{shot.narration or '无'}。")


def videos(root: Path, board: Storyboard, endpoint: Video, force: bool, wait: bool = True,
           image_endpoint: Optional[Image] = None, selected_shot: Optional[int] = None) -> None:
    if selected_shot is not None and not 1 <= selected_shot <= len(board.shots):
        raise ValueError(f"找不到镜头 {selected_shot}，可用范围是 1 到 {len(board.shots)}")
    resolved_reference_urls = {}
    for number, shot in enumerate(board.shots, 1):
        if selected_shot is not None and number != selected_shot:
            continue
        target = root / "video" / f"{number:03}.mp4"
        task = target.with_suffix(".task")
        cancelled = target.with_suffix(".cancelled")
        if cancelled.is_file() and not force:
            logging.warning("跳过已本地取消的视频任务：%s", target.name)
            continue
        use_multi_reference = (
            endpoint.provider == "kling" and getattr(endpoint, "mode", "image-to-video") == "omni"
        )
        reference_images = (_reference_images(
            root, shot, number, endpoint.reference_strategy, multiple=use_multi_reference
        ) if endpoint.use_reference_image else [])
        reference = reference_images[0].path if reference_images else None
        people = "、".join(shot.characters) if shot.characters else "无人物"
        if reference_images:
            reference_label = ", ".join(
                f"{item.id}={item.path.relative_to(root)}" for item in reference_images
            )
        elif endpoint.use_reference_image:
            reference_label = "无（未找到人物或环境底图）"
        else:
            reference_label = "未启用首帧"
        logging.info("镜头 %03d 映射：人物=%s，环境=%s，参考图=%s",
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
            reference_urls = []
            for item in reference_images:
                reference_url = ""
                if endpoint.provider in {"kling", "jimeng"}:
                    sidecar = item.path.with_suffix(".url")
                    if sidecar.is_file():
                        reference_url = sidecar.read_text(encoding="utf-8").strip()
                    elif item.path in resolved_reference_urls:
                        reference_url = resolved_reference_urls[item.path]
                    elif image_endpoint is not None:
                        reference_url = resolve_reference_url(
                            image_endpoint, item.path, item.path.relative_to(root).as_posix()
                        )
                        resolved_reference_urls[item.path] = reference_url
                    else:
                        raise ValueError("视频需要图片 endpoint 配置来解析参考图 URL")
                if not reference_url:
                    if endpoint.provider in {"kling", "jimeng"}:
                        raise ValueError(f"参考图 URL 为空：{item.path}")
                    continue
                reference_urls.append(reference_url)
            prompt = _prompt(board, shot, reference, reference_images)
            submit_options = {"reference_url": reference_urls[0] if reference_urls else None}
            if use_multi_reference:
                submit_options.update(
                    reference_urls=reference_urls,
                    reference_ids=[item.id for item in reference_images],
                )
            try:
                task_id = submit_video(
                    endpoint, prompt, [item.path for item in reference_images], shot.duration,
                    **submit_options,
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
