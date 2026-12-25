import json
import subprocess
from copy import deepcopy
from pathlib import Path
from tempfile import TemporaryDirectory

import httpx

from .config import Endpoint, Text


class APIRequestError(RuntimeError):
    def __init__(self, message: str, status_code: int, code=None, request_id: str = ""):
        super().__init__(message)
        self.status_code = status_code
        self.code = code
        self.request_id = request_id


def strict_json_schema(schema: dict) -> dict:
    """Make a Pydantic schema acceptable to strict structured-output APIs.

    OpenAI Responses and the Codex CLI require every object property to be
    listed in ``required``. Optional values remain optional by accepting null,
    so this does not change the Pydantic model used to read legacy files.
    """
    result = deepcopy(schema)

    def visit(node):
        if isinstance(node, dict):
            properties = node.get("properties")
            if isinstance(properties, dict):
                node["required"] = list(properties)
            node.pop("default", None)
            for value in node.values():
                visit(value)
        elif isinstance(node, list):
            for value in node:
                visit(value)

    visit(result)
    return result


def request(endpoint: Endpoint, route: str, body=None, params=None, method=None) -> httpx.Response:
    url = endpoint.base_url.rstrip("/") + route
    response = httpx.request(
        method or ("GET" if body is None else "POST"),
        url,
        headers=endpoint.headers(),
        params=params,
        json=body,
        timeout=300,
    )
    if not response.is_success:
        detail = ""
        try:
            payload = response.json()
        except ValueError:
            payload = None
        if isinstance(payload, dict):
            parts = [
                f"{key}={payload[key]}"
                for key in ("code", "message", "request_id")
                if payload.get(key) not in (None, "")
            ]
            if parts:
                detail = "，" + ", ".join(parts)
        if not detail and response.text.strip():
            detail = f"，响应={response.text.strip()[:300]}"
        code = payload.get("code") if isinstance(payload, dict) else None
        request_id = payload.get("request_id", "") if isinstance(payload, dict) else ""
        raise APIRequestError(
            f"{endpoint.model} {route}: HTTP {response.status_code}{detail}",
            status_code=response.status_code,
            code=code,
            request_id=request_id,
        )
    return response


def generate_script(endpoint: Text, prompt: str, schema: dict) -> str:
    schema = strict_json_schema(schema)
    if endpoint.base_url:
        result = request(endpoint, "/responses", {
            "model": endpoint.model,
            "input": prompt,
            "text": {"format": {
                "type": "json_schema", "name": "storyboard", "strict": True, "schema": schema,
            }},
        }).json()
        for item in result.get("output") or []:
            for part in item.get("content") or []:
                if part.get("type") == "output_text":
                    return part["text"]
        raise RuntimeError("Responses API 未返回分镜文本，请检查模型是否支持结构化输出")

    with TemporaryDirectory() as directory:
        schema_file = Path(directory) / "schema.json"
        output = Path(directory) / "output.json"
        schema_file.write_text(json.dumps(schema), encoding="utf-8")
        try:
            process = subprocess.run(
                ["codex", "exec", "--ephemeral", "--skip-git-repo-check", "--sandbox", "read-only",
                 "--model", endpoint.model, "--output-schema", str(schema_file),
                 "--output-last-message", str(output), "-"],
                cwd=directory, input=prompt, text=True, capture_output=True, timeout=900,
            )
        except FileNotFoundError as error:
            raise RuntimeError(
                "找不到 codex 命令，请安装 Codex CLI，或配置 text.base_url 使用 Responses API"
            ) from error
        if process.returncode or not output.is_file():
            diagnostic = "\n".join(
                part.strip() for part in (process.stderr, process.stdout) if part and part.strip()
            )
            diagnostic = diagnostic[-1200:]
            diagnostic_lower = diagnostic.lower()
            if "not logged in" in diagnostic_lower or "login required" in diagnostic_lower:
                message = (
                    "Codex CLI 尚未登录。请先运行 `codex login`，完成登录后再生成分镜。"
                )
            elif any(term in diagnostic_lower for term in (
                "unauthorized", "forbidden", "permission", "model_not_found",
                "does not have access", "access denied", "api key",
            )):
                message = f"Codex 无法访问模型 {endpoint.model}，请检查模型权限或 API key"
            else:
                message = f"Codex 生成分镜失败，模型为 {endpoint.model}"
            if diagnostic:
                message += f"\nCodex 输出：{diagnostic}"
            raise RuntimeError(message)
        result = output.read_text(encoding="utf-8").strip()
        if not result:
            raise RuntimeError("Codex 生成分镜失败，输出文件为空")
        return result
