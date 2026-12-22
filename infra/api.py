import json
import subprocess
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
        process = subprocess.run(
            ["codex", "exec", "--ephemeral", "--skip-git-repo-check", "--sandbox", "read-only",
             "--model", endpoint.model, "--output-schema", str(schema_file),
             "--output-last-message", str(output), "-"],
            cwd=directory, input=prompt, text=True, capture_output=True, timeout=900,
        )
        if process.returncode or not output.is_file():
            raise RuntimeError(f"Codex 生成分镜失败，请检查登录状态和模型 {endpoint.model} 的访问权限")
        return output.read_text(encoding="utf-8")
