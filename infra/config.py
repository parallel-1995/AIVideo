import os
from pathlib import Path
from typing import List, Literal

from pydantic import BaseModel, ConfigDict, Field

try:
    import tomllib
except ImportError:
    import tomli as tomllib


class Endpoint(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True, strict=True)

    model: str
    base_url: str
    env_key: str
    auth_scheme: str = "Bearer"

    def headers(self):
        """Build request headers without storing secrets in the config file."""
        if not self.model or not self.base_url:
            raise ValueError("请在模型配置中填写 model 和 base_url")
        if not self.env_key:
            return {}
        key = os.getenv(self.env_key)
        if not key:
            raise ValueError(f"缺少 API 密钥环境变量：{self.env_key}")
        return {"Authorization": f"{self.auth_scheme} {key}"}


class Text(Endpoint):
    chunk_chars: int = Field(gt=0)
    # 分镜生成的提示技能。配置中可按需删减或增加作品目录中的自定义 skill。
    skills: List[str] = Field(default_factory=lambda: [
        "narrative-structure",
        "cinematic-language",
        "continuity",
        "visual-prompt",
        "sound-design",
        "quality-gate",
    ])
    skill_dir: str = "skills"


class Image(Endpoint):
    """图片生成异步接口配置。

    ``resolution`` keeps the historical Jimeng values and also accepts Kling's
    lower-case values. Kling Image 4.0 itself only accepts 2k, 4k and 8k.
    """

    provider: str = "jimeng"
    poll_seconds: int = Field(default=5, gt=0)
    timeout_seconds: int = Field(default=900, gt=0)
    resolution: Literal["720p", "1K", "2K", "4K", "2k", "4k", "8k"] = "2K"
    aspect_ratio: str = "16:9"
    scale: float = Field(default=0.5, ge=0, le=1)
    force_single: bool = True
    seed: int = -1
    reference_url_template: str = ""
    reference_upload_url_template: str = ""
    reference_upload_method: Literal["PUT", "POST"] = "PUT"
    reference_upload_env_key: str = ""
    reference_upload_auth_scheme: str = "Bearer"
    reference_upload_field: str = "file"


class Video(Endpoint):
    provider: str = "jimeng"
    generate_audio: bool
    poll_seconds: int = Field(gt=0)
    timeout_seconds: int = Field(gt=0)
    # 3.0 Pro 不提供独立的 resolution 入参；Kling 4.0 Flash 固定使用 720p。
    resolution: str = ""
    frames: int = Field(default=0, ge=0)
    aspect_ratio: str = "16:9"
    seed: int = -1
    use_reference_image: bool = True


class Audio(Endpoint):
    voice: str
    mux: bool


class Config(BaseModel):
    model_config = ConfigDict(extra="forbid")

    text: Text
    image: Image
    video: Video
    audio: Audio

    @classmethod
    def load(cls, path: Path):
        with path.open("rb") as source:
            config = tomllib.load(source)
        for name in ("text", "image", "video", "audio"):
            override = os.getenv(f"AIVIDEO_{name.upper()}_MODEL")
            if override:
                config.setdefault(name, {})["model"] = override
        return cls.model_validate(config)
