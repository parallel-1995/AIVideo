import base64
import logging
import mimetypes
import os
import time
from pathlib import Path
from typing import Any, Dict, List, Optional
from urllib.parse import quote, urlparse

import httpx

from .api import APIRequestError, request
from .config import Audio, Endpoint, Image, Video
from .providers import (ConcurrentLimitError, JIMENG_SEEDREAM46_MODEL,
                        get_provider)

IMAGE_DOWNLOAD_RETRIES = 3
IMAGE_DOWNLOAD_RETRY_SECONDS = 3
IMAGE_QUERY_RETRIES = 3
IMAGE_QUERY_RETRY_SECONDS = 3
VIDEO_DOWNLOAD_RETRIES = 3
VIDEO_DOWNLOAD_RETRY_SECONDS = 5
VIDEO_QUERY_RETRIES = 3
VIDEO_QUERY_RETRY_SECONDS = 3


def image_format(data: bytes) -> str:
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png"
    if data.startswith(b"\xff\xd8\xff"):
        return "jpeg"
    if data.startswith(b"RIFF") and data[8:12] == b"WEBP":
        return "webp"
    raise ValueError("图片不是有效的 PNG、JPEG 或 WebP 格式")


def _validate_reference_image(reference: Path) -> bytes:
    reference_data = reference.read_bytes()
    if len(reference_data) > 15 * 1024 * 1024:
        raise ValueError(f"参考图不能超过 15MB：{reference}")
    if image_format(reference_data) not in {"png", "jpeg"}:
        raise ValueError(f"参考图仅支持 PNG/JPEG：{reference}")
    return reference_data


def _format_reference_url(template: str, reference: Path,
                          reference_name: Optional[str]) -> str:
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
    """Upload a local reference image and return its public URL."""
    upload_template = endpoint.reference_upload_url_template or endpoint.reference_url_template
    if not upload_template:
        raise ValueError(
            "未配置参考图上传地址；请配置 image.reference_upload_url_template，"
            "或将 image.reference_url_template 配置为可写的 PUT/POST 地址"
        )
    if not endpoint.reference_url_template:
        raise ValueError(
            "未配置 image.reference_url_template，上传完成后无法得到模型可访问的公开 URL"
        )
    data = _validate_reference_image(reference)
    upload_url = _format_reference_url(upload_template, reference, reference_name)
    headers = _upload_headers(endpoint)
    content_type = mimetypes.guess_type(reference.name)[0] or "application/octet-stream"
    if endpoint.reference_upload_method == "PUT":
        response = httpx.put(
            upload_url, content=data,
            headers={**headers, "Content-Type": content_type}, timeout=120,
        )
    else:
        response = httpx.post(
            upload_url,
            files={endpoint.reference_upload_field: (reference.name, data, content_type)},
            headers=headers, timeout=120,
        )
    if not response.is_success:
        raise RuntimeError(f"参考图上传失败：HTTP {response.status_code}，请检查上传地址和权限")
    return _format_reference_url(endpoint.reference_url_template, reference, reference_name)


def _reference_urls(endpoint: Image, reference: Path,
                    reference_name: Optional[str]) -> List[str]:
    if endpoint.reference_upload_url_template:
        return [upload_reference_image(endpoint, reference, reference_name)]
    if not endpoint.reference_url_template:
        raise ValueError(
            "参考图必须是模型可访问的 HTTP(S) URL；请配置 image.reference_url_template，"
            "或清空分镜中的 reference"
        )
    _validate_reference_image(reference)
    return [_format_reference_url(endpoint.reference_url_template, reference, reference_name)]


def resolve_reference_url(endpoint: Image, reference: Path,
                          reference_name: Optional[str] = None) -> str:
    """Resolve and, when configured, upload a local image for a remote model."""
    return _reference_urls(endpoint, reference, reference_name)[0]


def submit_image(endpoint: Image, prompt: str, reference: Optional[Path] = None,
                 reference_name: Optional[str] = None) -> str:
    """Submit an image task through the endpoint's registered provider."""
    reference_url = resolve_reference_url(endpoint, reference, reference_name) if reference else None
    return get_provider(endpoint.provider).submit_image(endpoint, prompt, reference_url)


def query_image(endpoint: Image, task_id: str, return_url: bool = True) -> Dict[str, Any]:
    """Query an image task through the endpoint's registered provider."""
    return get_provider(endpoint.provider).query_image(endpoint, task_id, return_url)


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


def _query_image_with_retry(endpoint: Image, task_id: str,
                            return_url: bool = True) -> Dict[str, Any]:
    last_error: Optional[Exception] = None
    for attempt in range(1, IMAGE_QUERY_RETRIES + 1):
        try:
            return query_image(endpoint, task_id, return_url)
        except APIRequestError as error:
            if (endpoint.provider == "jimeng" and endpoint.model == JIMENG_SEEDREAM46_MODEL
                    and return_url and error.status_code >= 500):
                logging.warning(
                    "即梦 4.6 查询图片 URL 失败（%s），改用 base64 结果重试：%s",
                    error.code or error.status_code, error,
                )
                return query_image(endpoint, task_id, return_url=False)
            raise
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
    """Poll an image task and download its first result."""
    deadline = time.monotonic() + endpoint.timeout_seconds
    while time.monotonic() < deadline:
        result = _query_image_with_retry(endpoint, task_id)
        if result["status"] == "succeeded":
            if result.get("binary_data_base64"):
                return _decode_image(result["binary_data_base64"][0])
            try:
                return _download_image_url(result["image_urls"][0])
            except (IndexError, RuntimeError) as error:
                if endpoint.provider == "jimeng":
                    fallback = _query_image_with_retry(endpoint, task_id, return_url=False)
                    if fallback["status"] == "succeeded" and fallback.get("binary_data_base64"):
                        return _decode_image(fallback["binary_data_base64"][0])
                raise RuntimeError(
                    f"图片任务 {task_id} 已完成，但没有可用结果 URL：{error}"
                ) from error
        if result["status"] == "failed":
            detail = result["message"] or result["remote_status"]
            raise RuntimeError(f"图片任务 {task_id} 失败：{detail}")
        time.sleep(endpoint.poll_seconds)
    raise TimeoutError(f"图片任务 {task_id} 等待超时")


def image_result_url(endpoint: Image, task_id: str) -> str:
    """Return the provider result URL when the API exposes one.

    Kling result URLs can be reused as the next stage's first-frame URL, so
    callers may persist this value beside the downloaded local image.
    """
    result = _query_image_with_retry(endpoint, task_id)
    urls = result.get("image_urls") or []
    return str(urls[0]) if urls else ""


def generate_image(endpoint: Image, prompt: str, reference: Optional[Path] = None,
                   reference_name: Optional[str] = None) -> bytes:
    task_id = submit_image(endpoint, prompt, reference, reference_name)
    return download_image(endpoint, task_id)


def submit_video(endpoint: Video, prompt: str, references: List[Path], duration: int,
                 reference_url: Optional[str] = None,
                 reference_urls: Optional[List[str]] = None,
                 reference_ids: Optional[List[str]] = None) -> str:
    """Submit a video task through the endpoint's registered provider."""
    return get_provider(endpoint.provider).submit_video(
        endpoint, prompt, references, duration, reference_url=reference_url,
        reference_urls=reference_urls, reference_ids=reference_ids,
    )


def query_video(endpoint: Video, task_id: str) -> Dict[str, str]:
    return get_provider(endpoint.provider).query_video(endpoint, task_id)


def query_video_with_retry(endpoint: Video, task_id: str) -> Dict[str, str]:
    """Retry transient transport failures while querying an existing task.

    Querying is idempotent, so a TLS EOF or connection reset can safely be
    retried. A failed create request is deliberately handled elsewhere and is
    never resubmitted here.
    """
    last_error: Optional[Exception] = None
    for attempt in range(VIDEO_QUERY_RETRIES + 1):
        try:
            return query_video(endpoint, task_id)
        except httpx.HTTPError as error:
            last_error = error
            if attempt < VIDEO_QUERY_RETRIES:
                retry_number = attempt + 1
                logging.warning(
                    "视频任务 %s 查询网络失败，第 %d/%d 次重试：%s",
                    task_id, retry_number, VIDEO_QUERY_RETRIES, error,
                )
                time.sleep(VIDEO_QUERY_RETRY_SECONDS)
    raise RuntimeError(
        f"视频任务 {task_id} 查询失败（已重试 {VIDEO_QUERY_RETRIES} 次，共尝试 "
        f"{VIDEO_QUERY_RETRIES + 1} 次）：{last_error}"
    ) from last_error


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
        result = query_video_with_retry(endpoint, task_id)
        if result["status"] == "succeeded":
            if not result.get("video_url"):
                raise RuntimeError(f"视频任务 {task_id} 已完成，但没有可用视频 URL")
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
        "model": endpoint.model, "voice": endpoint.voice, "input": text,
        "response_format": "wav",
    }).content
    if data[:4] != b"RIFF" or data[8:12] != b"WAVE":
        raise RuntimeError("语音接口未按要求返回 WAV 音频")
    return data
