"""Provider adapters for image and video model APIs.

The rest of the project talks to this small interface instead of knowing the
wire format of a particular vendor. Add a provider by implementing an adapter
and registering it at the bottom of this module.
"""

import base64
import json
import math
from pathlib import Path
from typing import Any, Dict, List, Optional

from .api import APIRequestError, request
from .config import Endpoint, Image, Video


class ConcurrentLimitError(RuntimeError):
    """The provider rejected a non-idempotent create request due to limits."""


JIMENG_PENDING = {"in_queue", "generating"}
JIMENG_SEEDREAM46_MODEL = "jimeng_seedream46_cvtob"
JIMENG_VIDEO_T2V_V30_MODEL = "jimeng_t2v_v30"
JIMENG_VIDEO_I2V_FIRST_V30_MODEL = "jimeng_i2v_first_v30"
JIMENG_VIDEO_TI2V_V30_PRO_MODEL = "jimeng_ti2v_v30_pro"
JIMENG_SUBMIT_ROUTE = "/api/common/v3/submit_task_v2"
JIMENG_RESULT_ROUTE = "/api/common/v3/get_result_v2"

KLING_IMAGE_MODEL = "kling-image-4.0"
KLING_VIDEO_MODEL = "kling-4.0-flash"
KLING_IMAGE_ROUTE = "/image-generation/kling-4.0"
KLING_VIDEO_ROUTE = "/image-to-video/kling-4.0-flash"
KLING_VIDEO_OMNI_ROUTE = "/omni-video/kling-4.0-flash"
KLING_TASK_ROUTE = "/tasks"
KLING_PENDING = {"submitted", "processing", "queued", "running"}

IMAGE_DIMENSIONS = {
    "1K": {"1:1": (1024, 1024)},
    "2K": {"1:1": (2048, 2048), "4:3": (2304, 1728),
           "3:2": (2496, 1664), "16:9": (2560, 1440), "21:9": (3024, 1296)},
    "4K": {"1:1": (4096, 4096), "4:3": (4694, 3520),
           "3:2": (4992, 3328), "16:9": (5404, 3040), "21:9": (6198, 2656)},
}
IMAGE_AREA = {"1K": 1024 * 1024, "2K": 2048 * 2048, "4K": 4096 * 4096}
VIDEO_ASPECT_RATIOS = {"21:9", "16:9", "4:3", "1:1", "3:4", "9:16"}


def _jimeng_request(endpoint: Endpoint, route: str, body: dict, media_type: str) -> dict:
    response = request(endpoint, route, body, method="POST").json()
    if response.get("code") != 10000:
        message = response.get("message", "未知错误")
        request_id = response.get("request_id", "")
        suffix = f"，request_id={request_id}" if request_id else ""
        if str(response.get("code")) == "50430":
            raise ConcurrentLimitError(f"即梦{media_type}接口达到并发限制：{message}{suffix}")
        raise RuntimeError(f"即梦{media_type}接口 {route} 失败：{message}{suffix}")
    return response


def _kling_request(endpoint: Endpoint, route: str, body: Optional[dict] = None,
                   media_type: str = "媒体", params: Optional[dict] = None,
                   method: Optional[str] = None) -> dict:
    response = request(endpoint, route, body, params=params, method=method).json()
    code = response.get("code", 0)
    if str(code) not in {"0", "None"}:
        message = response.get("message", "未知错误")
        request_id = response.get("request_id", "")
        suffix = f"，request_id={request_id}" if request_id else ""
        raise RuntimeError(f"Kling{media_type}接口 {route} 失败：{message}{suffix}")
    return response


def _task_data(response: dict) -> dict:
    data = response.get("data") or {}
    if isinstance(data, list):
        return data[0] if data else {}
    if not isinstance(data, dict):
        return {}
    for key in ("task", "result"):
        value = data.get(key)
        if isinstance(value, dict):
            return value
    for key in ("tasks", "results"):
        value = data.get(key)
        if isinstance(value, list):
            return value[0] if value else {}
    return data


def _status(data: dict, pending: set[str]) -> str:
    raw = str(data.get("status") or data.get("task_status") or "unknown").lower()
    if raw in pending:
        return "pending"
    if raw in {"succeeded", "succeed", "success", "done", "completed", "complete"}:
        return "succeeded"
    if raw in {"failed", "failure", "error", "cancelled", "canceled", "expired"}:
        return "failed"
    return "unknown"


def _outputs(data: dict) -> List[dict]:
    outputs = data.get("outputs")
    if not outputs and isinstance(data.get("task_result"), dict):
        result = data["task_result"]
        outputs = result.get("outputs") or result.get("images") or result.get("videos")
    if isinstance(outputs, dict):
        outputs = [outputs]
    return [item for item in (outputs or []) if isinstance(item, dict)]


def _output_urls(data: dict, output_type: str) -> List[str]:
    urls = []
    for output in _outputs(data):
        if output.get("type") not in (None, output_type):
            continue
        url = output.get("url") or output.get("watermark_url")
        if url:
            urls.append(str(url))
    return urls


def _jimeng_dimensions(endpoint: Image) -> tuple[int, int]:
    resolution = endpoint.resolution.upper()
    dimensions = IMAGE_DIMENSIONS.get(resolution, {})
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
    area = IMAGE_AREA[resolution]
    width = math.ceil(math.sqrt(area * ratio))
    height = math.ceil(math.sqrt(area / ratio))
    return width, height


def _jimeng_scale(endpoint: Image):
    if endpoint.model == JIMENG_SEEDREAM46_MODEL:
        return max(1, min(100, round(endpoint.scale * 100)))
    return endpoint.scale


def _image_base64(path: Path) -> str:
    data = path.read_bytes()
    if len(data) > 4.7 * 1024 * 1024:
        raise ValueError(f"即梦首帧图片不能超过 4.7MB：{path}")
    if not (data.startswith(b"\x89PNG\r\n\x1a\n") or data.startswith(b"\xff\xd8\xff")):
        raise ValueError(f"即梦首帧图片仅支持 PNG/JPEG：{path}")
    return base64.b64encode(data).decode("ascii")


class ProviderAdapter:
    """Protocol implemented by one vendor or API family."""

    name = ""

    def submit_image(self, endpoint: Image, prompt: str,
                     reference_url: Optional[str] = None) -> str:
        raise ValueError(f"provider {self.name} 不支持图片生成")

    def query_image(self, endpoint: Image, task_id: str,
                    return_url: bool = True) -> Dict[str, Any]:
        raise ValueError(f"provider {self.name} 不支持图片查询")

    def submit_video(self, endpoint: Video, prompt: str, references: List[Path],
                     duration: int, reference_url: Optional[str] = None,
                     reference_urls: Optional[List[str]] = None,
                     reference_ids: Optional[List[str]] = None) -> str:
        raise ValueError(f"provider {self.name} 不支持视频生成")

    def query_video(self, endpoint: Video, task_id: str) -> Dict[str, str]:
        raise ValueError(f"provider {self.name} 不支持视频查询")


class JimengAdapter(ProviderAdapter):
    name = "jimeng"

    def submit_image(self, endpoint, prompt, reference_url=None):
        width, height = _jimeng_dimensions(endpoint)
        body: Dict[str, Any] = {
            "req_key": endpoint.model,
            "prompt": prompt,
            "width": width,
            "height": height,
            "scale": _jimeng_scale(endpoint),
            "force_single": endpoint.force_single,
        }
        if endpoint.model != JIMENG_SEEDREAM46_MODEL:
            body["seed"] = endpoint.seed
        if reference_url:
            body["image_urls"] = [reference_url]
        result = _jimeng_request(endpoint, JIMENG_SUBMIT_ROUTE, body, "图片")
        task_id = (result.get("data") or {}).get("task_id")
        if not task_id:
            raise RuntimeError("即梦图片提交接口未返回 data.task_id")
        return str(task_id)

    def query_image(self, endpoint, task_id, return_url=True):
        body = {"req_key": endpoint.model, "task_id": str(task_id)}
        if return_url and endpoint.model != JIMENG_SEEDREAM46_MODEL:
            body["req_json"] = json.dumps(
                {"return_url": True}, ensure_ascii=False, separators=(",", ":")
            )
        result = _jimeng_request(endpoint, JIMENG_RESULT_ROUTE, body, "图片")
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
        return {"status": status, "remote_status": raw_status,
                "image_urls": data.get("image_urls") or [],
                "binary_data_base64": data.get("binary_data_base64") or [],
                "message": result.get("message", "")}

    def submit_video(self, endpoint, prompt, references, duration, reference_url=None,
                     reference_urls=None, reference_ids=None):
        if len(references) > 1:
            raise ValueError("即梦图生视频只支持 1 张首帧图，请在镜头中只选择一个标准底图")
        frames = endpoint.frames or (121 if duration <= 5 else 241)
        if frames not in {121, 241}:
            raise ValueError("即梦视频 frames 只支持 121（5 秒）或 241（10 秒），或配置为 0 自动选择")
        if (endpoint.model != JIMENG_VIDEO_I2V_FIRST_V30_MODEL
                and endpoint.aspect_ratio not in VIDEO_ASPECT_RATIOS):
            raise ValueError(f"即梦视频 aspect_ratio 不支持：{endpoint.aspect_ratio}")
        body: Dict[str, Any] = {
            "req_key": endpoint.model, "prompt": prompt,
            "frames": frames, "seed": endpoint.seed,
        }
        if endpoint.model == JIMENG_VIDEO_I2V_FIRST_V30_MODEL:
            # 普通 3.0 的 720P 首帧接口没有 resolution 或 aspect_ratio 字段，
            # 画幅会按输入首帧处理。首帧是该 req_key 的必选输入。
            if not references and not reference_url:
                raise ValueError(
                    "即梦视频 3.0 首帧模型必须提供首帧图，请开启 video.use_reference_image "
                    "并准备人物或环境底图"
                )
            if reference_url:
                body["image_urls"] = [reference_url]
            else:
                body["binary_data_base64"] = [_image_base64(references[0])]
        elif endpoint.model == JIMENG_VIDEO_T2V_V30_MODEL:
            # 普通 3.0 文生视频允许 aspect_ratio，但不接受首帧图片。
            if references or reference_url:
                raise ValueError(
                    "即梦视频 3.0 文生模型不支持首帧图，请将 model 改为 "
                    f"{JIMENG_VIDEO_I2V_FIRST_V30_MODEL}"
                )
            body["aspect_ratio"] = endpoint.aspect_ratio
        elif endpoint.model == JIMENG_VIDEO_TI2V_V30_PRO_MODEL:
            # 3.0 Pro 的官方请求体支持 aspect_ratio，但没有 resolution 字段。
            body["aspect_ratio"] = endpoint.aspect_ratio
            if references:
                if reference_url:
                    body["image_urls"] = [reference_url]
                else:
                    body["binary_data_base64"] = [_image_base64(references[0])]
        else:
            # 保留旧兼容配置的请求格式。新增模型应在这里声明自己的字段，
            # 避免把其他模型的请求参数混用。
            body["aspect_ratio"] = endpoint.aspect_ratio
            if endpoint.resolution:
                body["resolution"] = endpoint.resolution
            if references:
                if reference_url:
                    body["image_urls"] = [reference_url]
                else:
                    body["binary_data_base64"] = [_image_base64(references[0])]
        try:
            result = _jimeng_request(endpoint, JIMENG_SUBMIT_ROUTE, body, "视频")
        except (APIRequestError, ConcurrentLimitError) as error:
            is_limit = isinstance(error, ConcurrentLimitError) or (
                isinstance(error, APIRequestError) and error.status_code == 429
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

    def query_video(self, endpoint, task_id):
        result = _jimeng_request(endpoint, JIMENG_RESULT_ROUTE,
                                 {"req_key": endpoint.model, "task_id": str(task_id)}, "视频")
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
        return {"status": status, "remote_status": raw_status,
                "video_url": data.get("video_url", ""),
                "message": result.get("message", "")}


class KlingAdapter(ProviderAdapter):
    name = "kling"

    @staticmethod
    def _image_resolution(value: str) -> str:
        mapping = {"720p": "2k", "1K": "2k", "2K": "2k", "2k": "2k",
                   "4K": "4k", "4k": "4k", "8k": "8k"}
        try:
            return mapping[value]
        except KeyError as error:
            raise ValueError("Kling 图片 resolution 只支持 720p（映射为 2k）、2k、4k 或 8k") from error

    def submit_image(self, endpoint, prompt, reference_url=None):
        if endpoint.model != KLING_IMAGE_MODEL:
            raise ValueError(
                f"Kling 图片适配器只支持 {KLING_IMAGE_MODEL}，当前模型为 {endpoint.model}"
            )
        contents: List[Dict[str, str]] = [{"type": "prompt", "text": prompt}]
        if reference_url:
            contents.append({"type": "refer_image", "url": reference_url, "id": "reference"})
        body = {"contents": contents, "settings": {
            "result_type": "single", "n": 1,
            "resolution": self._image_resolution(endpoint.resolution),
            "aspect_ratio": endpoint.aspect_ratio,
        }, "options": {"watermark_info": {"enabled": False}}}
        result = _kling_request(endpoint, KLING_IMAGE_ROUTE, body, "图片")
        data = _task_data(result)
        task_id = data.get("id") or data.get("task_id")
        if not task_id:
            raise RuntimeError("Kling 图片提交接口未返回 data.id")
        return str(task_id)

    def query_image(self, endpoint, task_id, return_url=True):
        result = _kling_request(endpoint, KLING_TASK_ROUTE, media_type="图片",
                                params={"task_ids": str(task_id)}, method="GET")
        data = _task_data(result)
        raw_status = data.get("status") or data.get("task_status") or "unknown"
        return {"status": _status(data, KLING_PENDING), "remote_status": str(raw_status),
                "image_urls": _output_urls(data, "image"), "binary_data_base64": [],
                "message": data.get("message") or result.get("message", "")}

    def submit_video(self, endpoint, prompt, references, duration, reference_url=None,
                     reference_urls=None, reference_ids=None):
        if endpoint.model != KLING_VIDEO_MODEL:
            raise ValueError(
                f"Kling 视频适配器只支持 {KLING_VIDEO_MODEL}，当前模型为 {endpoint.model}"
            )
        if not 1 <= int(duration) <= 20:
            raise ValueError("Kling 4.0 Flash 视频 duration 必须在 1 到 20 秒之间")
        if (endpoint.resolution or "720p") != "720p":
            raise ValueError("Kling 4.0 Flash 官方只支持 720p 视频分辨率")
        urls = list(reference_urls or [])
        if not urls and reference_url:
            urls = [reference_url]
        if len(urls) != len(references):
            raise ValueError("Kling 视频参考图数量与 URL 数量不一致，请检查底图公开 URL 配置")
        if not urls:
            raise ValueError(
                "Kling 4.0 Flash 视频需要至少一张底图。请提供底图，并配置 image.reference_url_template "
                "以及可选的 image.reference_upload_url_template，使底图可被 Kling 访问"
            )
        mode = getattr(endpoint, "mode", "image-to-video")
        if mode == "image-to-video":
            if len(urls) > 1:
                raise ValueError('Kling image-to-video 模式只支持 1 张首帧图，请改用 mode = "omni"')
            contents = [{"type": "prompt", "text": prompt},
                        {"type": "first_frame", "url": urls[0]}]
            route = KLING_VIDEO_ROUTE
        else:
            if len(urls) > 10:
                raise ValueError("Kling Omni 视频最多支持 10 张图片参考图")
            ids = list(reference_ids or [])
            if len(ids) != len(urls):
                ids = [f"image_{index}" for index in range(1, len(urls) + 1)]
            contents = [{"type": "prompt", "text": prompt}]
            for index, url in enumerate(urls):
                item = {
                    "type": "first_frame" if index == 0 else "refer_image",
                    "url": url,
                    "id": ids[index],
                }
                contents.append(item)
            route = KLING_VIDEO_OMNI_ROUTE
        settings = {"resolution": "720p", "duration": int(duration)}
        if mode == "omni":
            settings["aspect_ratio"] = endpoint.aspect_ratio
        body = {"contents": contents, "settings": settings,
                "options": {"watermark_info": {"enabled": True}}}
        result = _kling_request(endpoint, route, body, "视频")
        data = _task_data(result)
        task_id = data.get("id") or data.get("task_id")
        if not task_id:
            raise RuntimeError("Kling 视频提交接口未返回 data.id")
        return str(task_id)

    def query_video(self, endpoint, task_id):
        result = _kling_request(endpoint, KLING_TASK_ROUTE, media_type="视频",
                                params={"task_ids": str(task_id)}, method="GET")
        data = _task_data(result)
        raw_status = data.get("status") or data.get("task_status") or "unknown"
        urls = _output_urls(data, "video")
        return {"status": _status(data, KLING_PENDING), "remote_status": str(raw_status),
                "video_url": urls[0] if urls else "",
                "message": data.get("message") or result.get("message", "")}


class ProviderRegistry:
    def __init__(self):
        self._adapters: Dict[str, ProviderAdapter] = {}

    def register(self, adapter: ProviderAdapter) -> None:
        self._adapters[adapter.name] = adapter

    def get(self, provider: str) -> ProviderAdapter:
        try:
            return self._adapters[provider]
        except KeyError as error:
            available = ", ".join(sorted(self._adapters))
            raise ValueError(f"暂不支持 provider：{provider}，可选 {available}") from error


registry = ProviderRegistry()
registry.register(JimengAdapter())
registry.register(KlingAdapter())


def get_provider(provider: str) -> ProviderAdapter:
    """Return the registered adapter for an endpoint's provider name."""
    return registry.get(provider)
