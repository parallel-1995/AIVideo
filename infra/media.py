import base64
import json
import logging
import math
import mimetypes
import os
import time
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import quote, urlparse

import httpx

from .api import APIRequestError, request
from .config import Audio, Endpoint, Image, Video


JIMENG_API_KEY_SUBMIT_ROUTE = "/api/common/v3/submit_task_v2"
JIMENG_API_KEY_RESULT_ROUTE = "/api/common/v3/get_result_v2"
JIMENG_PENDING = {"in_queue", "generating"}
IMAGE_DOWNLOAD_RETRIES = 3
IMAGE_DOWNLOAD_RETRY_SECONDS = 3
IMAGE_QUERY_RETRIES = 3
IMAGE_QUERY_RETRY_SECONDS = 3
VIDEO_DOWNLOAD_RETRIES = 3
VIDEO_DOWNLOAD_RETRY_SECONDS = 5


class ConcurrentLimitError(RuntimeError):
    pass
IMAGE_DIMENSIONS = {
    "1K": {"1:1": (1024, 1024)},
    "2K": {
        "1:1": (2048, 2048),
        "4:3": (2304, 1728),
        "3:2": (2496, 1664),
        "16:9": (2560, 1440),
        "21:9": (3024, 1296),
    },
    "4K": {
        "1:1": (4096, 4096),
        "4:3": (4694, 3520),
        "3:2": (4992, 3328),
        "16:9": (5404, 3040),
        "21:9": (6198, 2656),
    },
}
IMAGE_AREA = {"1K": 1024 * 1024, "2K": 2048 * 2048, "4K": 4096 * 4096}
VIDEO_ASPECT_RATIOS = {"21:9", "16:9", "4:3", "1:1", "3:4", "9:16"}


def image_format(data: bytes) -> str:
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return "webp"
    raise ValueError("图片不是有效的 PNG、JPEG 或 WebP 格式")


def image_base64(path: Path) -> str:
    """Encode a local PNG/JPEG as the video first-frame payload."""
    data = path.read_bytes()
    if len(data) > 4.7 * 1024 * 1024:
        raise ValueError(f"即梦首帧图片不能超过 4.7MB：{path}")
    if image_format(data) not in {"png", "jpeg"}:
        raise ValueError(f"即梦首帧图片仅支持 PNG/JPEG：{path}")
    return base64.b64encode(data).decode("ascii")


def _jimeng_request(endpoint: Endpoint, route: str, body: dict, media_type: str) -> dict:
    response = request(
        endpoint,
        route,
        body,
        method="POST",
    ).json()
    if response.get("code") != 10000:
        message = response.get("message", "未知错误")
        request_id = response.get("request_id", "")
        suffix = f"，request_id={request_id}" if request_id else ""
        if str(response.get("code")) == "50430":
            raise ConcurrentLimitError(f"即梦{media_type}接口达到并发限制：{message}{suffix}")
        raise RuntimeError(f"即梦{media_type}接口 {route} 失败：{message}{suffix}")
    return response


def _image_dimensions(endpoint: Image) -> tuple[int, int]:
    dimensions = IMAGE_DIMENSIONS.get(endpoint.resolution, {})
    if endpoint.aspect_ratio in dimensions:
        return dimensions[endpoint.aspect_ratio]
    try:
        width_ratio, height_ratio = (int(part) for part in endpoint.aspect_ratio.split(":", 1))
    except (TypeError, ValueError) as error:
        raise ValueError("image.aspect_ratio 必须是类似 16:9 的正整数比例") from error
    if width_ratio <= 0 or height_ratio <= 0:
        raise ValueError("image.aspect_ratio 必须是类似 16:9 的正整数比例")
    ratio = width_ratio / height_ratio
    if not 1 / 3 <= ratio <= 3:
        raise ValueError("image.aspect_ratio 的宽高比必须在 1/3 到 3 之间")
    area = IMAGE_AREA[endpoint.resolution]
    width = math.ceil(math.sqrt(area * ratio))
    height = math.ceil(math.sqrt(area / ratio))
    return width, height


def _validate_reference_image(reference: Path) -> bytes:
    reference_data = reference.read_bytes()
    if len(reference_data) > 15 * 1024 * 1024:
        raise ValueError(f"即梦图片参考图不能超过 15MB：{reference}")
    if image_format(reference_data) not in {"png", "jpeg"}:
        raise ValueError(f"即梦图片参考图仅支持 PNG/JPEG：{reference}")
    return reference_data


def _format_reference_url(template: str, reference: Path, reference_name: Optional[str]) -> str:
    if not template:
        raise ValueError("参考图 URL 模板不能为空")
    try:
        url = template.format(
            path=quote(reference_name or reference.name, safe="/"),
            name=quote(reference.name),
        )
    except KeyError as error:
        raise ValueError("image.reference_url_template 只支持 {path} 和 {name} 占位符") from error
    if not url.startswith(("http://", "https://")):
        raise ValueError("参考图 URL 模板必须生成 http:// 或 https:// URL")
    return url


def _upload_headers(endpoint: Image) -> Dict[str, str]:
    if not endpoint.reference_upload_env_key:
        return {}
    key = os.getenv(endpoint.reference_upload_env_key)
    if not key:
        raise ValueError(f"缺少参考图上传密钥环境变量：{endpoint.reference_upload_env_key}")
    return {"Authorization": f"{endpoint.reference_upload_auth_scheme} {key}"}


def upload_reference_image(endpoint: Image, reference: Path,
                           reference_name: Optional[str] = None) -> str:
    """Upload a local reference image and return its public URL.

    ``reference_upload_url_template`` is the writable upload endpoint. The
    returned URL is rendered from ``reference_url_template`` and is sent to
    Jimeng as an ``image_urls`` item.
    """
    upload_template = endpoint.reference_upload_url_template or endpoint.reference_url_template
    if not upload_template:
        raise ValueError(
            "未配置参考图上传地址；请配置 image.reference_upload_url_template，"
            "或将 image.reference_url_template 配置为可写的 PUT/POST 地址"
        )
    if not endpoint.reference_url_template:
        raise ValueError(
            "未配置 image.reference_url_template，上传完成后无法得到即梦可访问的公开 URL"
        )
    data = _validate_reference_image(reference)
    upload_url = _format_reference_url(upload_template, reference, reference_name)
    headers = _upload_headers(endpoint)
    content_type = mimetypes.guess_type(reference.name)[0] or "application/octet-stream"
    if endpoint.reference_upload_method == "PUT":
        response = httpx.put(
            upload_url,
            content=data,
            headers={**headers, "Content-Type": content_type},
            timeout=120,
        )
    else:
        response = httpx.post(
            upload_url,
            files={endpoint.reference_upload_field: (reference.name, data, content_type)},
            headers=headers,
            timeout=120,
        )
    if not response.is_success:
        raise RuntimeError(
            f"参考图上传失败：HTTP {response.status_code}，请检查上传地址和权限"
        )
    return _format_reference_url(endpoint.reference_url_template, reference, reference_name)


def _reference_urls(endpoint: Image, reference: Path, reference_name: Optional[str]) -> List[str]:
    if endpoint.reference_upload_url_template:
        return [upload_reference_image(endpoint, reference, reference_name)]
    if not endpoint.reference_url_template:
        raise ValueError(
            "即梦图片 4.0 的参考图字段是 image_urls，必须是即梦可访问的 HTTP(S) URL；"
            "请配置 image.reference_url_template，或清空分镜中的 reference"
        )
    _validate_reference_image(reference)
    return [_format_reference_url(endpoint.reference_url_template, reference, reference_name)]


def submit_image(endpoint: Image, prompt: str, reference: Optional[Path] = None,
                 reference_name: Optional[str] = None) -> str:
    """提交即梦图片 4.0 异步任务并返回任务 ID。"""
    if endpoint.provider != "jimeng":
        raise ValueError(f"暂不支持图片 provider：{endpoint.provider}，请配置 provider = \"jimeng\"")
    if len(prompt) > 800:
        logging.warning("即梦图片 prompt 超过 800 个字符，可能影响出图效果：%d", len(prompt))
    width, height = _image_dimensions(endpoint)
    body: Dict[str, Any] = {
        "req_key": endpoint.model,
        "prompt": prompt,
        "width": width,
        "height": height,
        "scale": endpoint.scale,
        "force_single": endpoint.force_single,
        "seed": endpoint.seed,
    }
    if reference:
        body["image_urls"] = _reference_urls(endpoint, reference, reference_name)
    result = _jimeng_request(endpoint, JIMENG_API_KEY_SUBMIT_ROUTE, body, "图片")
    task_id = (result.get("data") or {}).get("task_id")
    if not task_id:
        raise RuntimeError("即梦图片提交接口未返回 data.task_id")
    return str(task_id)


def query_image(endpoint: Image, task_id: str, return_url: bool = True) -> Dict[str, Any]:
    """查询图片任务状态，并请求返回图片 URL 以便下载。"""
    result = _jimeng_request(endpoint, JIMENG_API_KEY_RESULT_ROUTE, {
        "req_key": endpoint.model,
        "task_id": str(task_id),
        "req_json": json.dumps({"return_url": return_url}, ensure_ascii=False, separators=(",", ":")),
    }, "图片")
    data = result.get("data") or {}
    raw_status = data.get("status", "unknown")
    has_image = bool(data.get("image_urls") or data.get("binary_data_base64"))
    if raw_status in JIMENG_PENDING:
        status = "pending"
    elif raw_status == "done" and has_image:
        status = "succeeded"
    elif raw_status in {"not_found", "expired"}:
        status = "failed"
    elif raw_status == "done":
        status = "failed"
    else:
        status = "unknown"
    return {
        "status": status,
        "remote_status": raw_status,
        "image_urls": data.get("image_urls") or [],
        "binary_data_base64": data.get("binary_data_base64") or [],
        "message": result.get("message", ""),
    }


def _decode_image(value: str) -> bytes:
    if value.startswith("data:") and "," in value:
        value = value.split(",", 1)[1]
    return base64.b64decode(value, validate=True)


def _download_image_url(url: str) -> bytes:
    host = urlparse(url).netloc or "unknown-host"
    last_error: Optional[Exception] = None
    for attempt in range(1, IMAGE_DOWNLOAD_RETRIES + 1):
        try:
            response = httpx.get(url, follow_redirects=True, timeout=120)
            response.raise_for_status()
            if not response.content:
                raise RuntimeError("响应内容为空")
            return response.content
        except (httpx.HTTPError, RuntimeError) as error:
            last_error = error
            if attempt < IMAGE_DOWNLOAD_RETRIES:
                logging.warning("图片结果下载失败（%s），第 %d/%d 次重试：%s",
                                host, attempt, IMAGE_DOWNLOAD_RETRIES, error)
                time.sleep(IMAGE_DOWNLOAD_RETRY_SECONDS)
    raise RuntimeError(
        f"图片结果 URL 下载失败（{host}，已重试 {IMAGE_DOWNLOAD_RETRIES} 次）：{last_error}"
    ) from last_error


def _query_image_with_retry(endpoint: Image, task_id: str, return_url: bool = True) -> Dict[str, Any]:
    last_error: Optional[Exception] = None
    for attempt in range(1, IMAGE_QUERY_RETRIES + 1):
        try:
            return query_image(endpoint, task_id, return_url)
        except httpx.HTTPError as error:
            last_error = error
            if attempt < IMAGE_QUERY_RETRIES:
                logging.warning("图片任务 %s 查询失败，第 %d/%d 次重试：%s",
                                task_id, attempt, IMAGE_QUERY_RETRIES, error)
                time.sleep(IMAGE_QUERY_RETRY_SECONDS)
    raise RuntimeError(
        f"图片任务 {task_id} 查询失败（已重试 {IMAGE_QUERY_RETRIES} 次）：{last_error}"
    ) from last_error


def download_image(endpoint: Image, task_id: str) -> bytes:
    """轮询图片任务并下载第一张结果图。"""
    deadline = time.monotonic() + endpoint.timeout_seconds
    while time.monotonic() < deadline:
        result = _query_image_with_retry(endpoint, task_id)
        if result["status"] == "succeeded":
            if result["binary_data_base64"]:
                return _decode_image(result["binary_data_base64"][0])
            try:
                return _download_image_url(result["image_urls"][0])
            except RuntimeError as error:
                logging.warning("图片任务 %s 的结果 URL 不可下载，尝试直接获取 base64：%s", task_id, error)
                fallback = _query_image_with_retry(endpoint, task_id, return_url=False)
                if fallback["status"] == "succeeded" and fallback["binary_data_base64"]:
                    return _decode_image(fallback["binary_data_base64"][0])
                raise RuntimeError(
                    f"图片任务 {task_id} 已完成，但 URL 和 base64 结果均不可用：{error}"
                ) from error
        if result["status"] == "failed":
            detail = result["message"] or result["remote_status"]
            raise RuntimeError(f"图片任务 {task_id} 失败：{detail}")
        time.sleep(endpoint.poll_seconds)
    raise TimeoutError(f"图片任务 {task_id} 等待超时")


def generate_image(endpoint: Image, prompt: str, reference: Optional[Path] = None,
                   reference_name: Optional[str] = None) -> bytes:
    """提交并等待即梦图片 4.0 任务，返回图片二进制。"""
    task_id = submit_image(endpoint, prompt, reference, reference_name)
    return download_image(endpoint, task_id)


def submit_video(endpoint: Video, prompt: str, references: List[Path], duration: int) -> str:
    if endpoint.provider != "jimeng":
        raise ValueError(f"暂不支持视频 provider：{endpoint.provider}，请配置 provider = \"jimeng\"")
    if len(references) > 1:
        raise ValueError("即梦图生视频只支持 1 张首帧图，请在镜头中只选择一个标准底图")
    frames = endpoint.frames or (121 if duration <= 5 else 241)
    if frames not in {121, 241}:
        raise ValueError("即梦视频 frames 只支持 121（5 秒）或 241（10 秒），或配置为 0 自动选择")
    if endpoint.aspect_ratio not in VIDEO_ASPECT_RATIOS:
        raise ValueError(f"即梦视频 aspect_ratio 不支持：{endpoint.aspect_ratio}")
    body = {
        "req_key": endpoint.model,
        "prompt": prompt,
        "frames": frames,
        "aspect_ratio": endpoint.aspect_ratio,
        "seed": endpoint.seed,
    }
    if endpoint.resolution:
        body["resolution"] = endpoint.resolution
    if references:
        body["binary_data_base64"] = [image_base64(references[0])]
    try:
        result = _jimeng_request(endpoint, JIMENG_API_KEY_SUBMIT_ROUTE, body, "视频")
    except (APIRequestError, ConcurrentLimitError) as error:
        is_limit = isinstance(error, ConcurrentLimitError) or (
            isinstance(error, APIRequestError)
            and error.status_code == 429
            and str(error.code) == "50430"
        )
        if not is_limit:
            raise
        raise ConcurrentLimitError(
            "即梦视频提交返回并发限制；为避免非幂等提交造成重复任务，本次不自动重试。"
            f"客户端未取得 task_id，远端是否已接受本次请求需要单独确认：{error}"
        ) from error
    task_id = (result.get("data") or {}).get("task_id")
    if not task_id:
        raise RuntimeError("即梦视频提交接口未返回 data.task_id")
    return str(task_id)


def query_video(endpoint: Video, task_id: str) -> Dict[str, str]:
    if endpoint.provider != "jimeng":
        raise ValueError(f"暂不支持视频 provider：{endpoint.provider}，请配置 provider = \"jimeng\"")
    result = _jimeng_request(endpoint, JIMENG_API_KEY_RESULT_ROUTE, {
        "req_key": endpoint.model,
        "task_id": str(task_id),
    }, "视频")
    data = result.get("data") or {}
    raw_status = data.get("status", "unknown")
    if raw_status in JIMENG_PENDING:
        status = "pending"
    elif raw_status == "done" and data.get("video_url"):
        status = "succeeded"
    elif raw_status in {"not_found", "expired"}:
        status = "failed"
    elif raw_status == "done":
        status = "failed"
    else:
        status = "unknown"
    return {
        "status": status,
        "remote_status": raw_status,
        "video_url": data.get("video_url", ""),
        "message": result.get("message", ""),
    }


def _download(url: str, target: Path):
    with httpx.stream("GET", url, timeout=300, follow_redirects=True) as response:
        response.raise_for_status()
        with target.open("wb") as output:
            for chunk in response.iter_bytes():
                output.write(chunk)
    with target.open("rb") as video:
        if video.read(12)[4:8] != b"ftyp":
            raise RuntimeError("下载结果不是 MP4 视频")


def _download_with_retry(url: str, task_id: str, target: Path):
    last_error = None
    for attempt in range(VIDEO_DOWNLOAD_RETRIES + 1):
        try:
            _download(url, target)
            return
        except (httpx.HTTPError, OSError, RuntimeError) as error:
            last_error = error
            if attempt < VIDEO_DOWNLOAD_RETRIES:
                retry_number = attempt + 1
                logging.warning("视频任务 %s 下载失败，第 %d/%d 次重试（不会重新提交任务）：%s",
                                task_id, retry_number, VIDEO_DOWNLOAD_RETRIES, error)
                time.sleep(VIDEO_DOWNLOAD_RETRY_SECONDS)
    raise RuntimeError(
        f"视频任务 {task_id} 已完成，但结果下载失败（已重试 {VIDEO_DOWNLOAD_RETRIES} 次，共尝试 "
        f"{VIDEO_DOWNLOAD_RETRIES + 1} 次）：{last_error}"
    ) from last_error


def download_video(endpoint: Video, task_id: str, target: Path):
    deadline = time.monotonic() + endpoint.timeout_seconds
    while time.monotonic() < deadline:
        result = query_video(endpoint, task_id)
        if result["status"] == "succeeded":
            _download_with_retry(result["video_url"], task_id, target)
            return
        if result["status"] == "failed":
            detail = result["message"] or result["remote_status"]
            raise RuntimeError(f"视频任务 {task_id} 失败：{detail}，可用 --force 重新提交")
        time.sleep(endpoint.poll_seconds)
    raise TimeoutError(f"视频任务 {task_id} 等待超时，再次运行可继续查询")


def speech(endpoint: Audio, text: str) -> bytes:
    if not endpoint.voice:
        raise ValueError("调用语音合成前请配置 audio.voice")
    data = request(endpoint, "/audio/speech", {
        "model": endpoint.model, "voice": endpoint.voice, "input": text, "response_format": "wav",
    }).content
    if data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        raise RuntimeError("语音接口未按要求返回 WAV 音频")
    return data
