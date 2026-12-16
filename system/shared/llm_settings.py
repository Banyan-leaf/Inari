"""DeepSeek 在线模型配置；密钥字段不进 repr。"""

from __future__ import annotations

from dataclasses import dataclass, field
import os


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        value = float(raw)
    except ValueError as exc:
        raise RuntimeError(f"{name} must be a number") from exc
    if value <= 0:
        raise RuntimeError(f"{name} must be positive")
    return value


@dataclass(frozen=True, slots=True)
class DeepSeekSettings:
    base_url: str
    api_key: str = field(repr=False)
    chat_model: str
    utility_model: str
    timeout_seconds: float = 45.0

    @classmethod
    def from_env(cls) -> "DeepSeekSettings | None":
        api_key = os.getenv("DEEPSEEK_API_KEY", "").strip()
        if not api_key:
            return None
        base_url = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com").strip().rstrip("/")
        if not base_url:
            raise RuntimeError("DEEPSEEK_BASE_URL must be non-empty")
        return cls(
            base_url=base_url,
            api_key=api_key,
            chat_model=os.getenv("DEEPSEEK_CHAT_MODEL", "deepseek-flash").strip(),
            utility_model=os.getenv("DEEPSEEK_UTILITY_MODEL", "deepseek-flash").strip(),
            timeout_seconds=_env_float("DEEPSEEK_TIMEOUT_SECONDS", 45.0),
        )
