"""OpenAI 兼容 Embedding 端点配置；DeepSeek 本身不提供 embeddings。"""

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
class EmbeddingSettings:
    base_url: str
    api_key: str = field(repr=False)
    model: str
    dimension: int
    timeout_seconds: float = 30.0

    @classmethod
    def from_env(cls) -> "EmbeddingSettings | None":
        base_url = os.getenv("EMBEDDING_BASE_URL", "").strip().rstrip("/")
        api_key = os.getenv("EMBEDDING_API_KEY", "").strip()
        model = os.getenv("EMBEDDING_MODEL", "").strip()
        dim_raw = os.getenv("EMBEDDING_DIM", "").strip()
        if not any((base_url, api_key, model, dim_raw)):
            return None
        if not (base_url and api_key and model and dim_raw):
            raise RuntimeError(
                "EMBEDDING_BASE_URL, EMBEDDING_API_KEY, EMBEDDING_MODEL and EMBEDDING_DIM must be set together"
            )
        try:
            dimension = int(dim_raw)
        except ValueError as exc:
            raise RuntimeError("EMBEDDING_DIM must be an integer") from exc
        if dimension < 1:
            raise RuntimeError("EMBEDDING_DIM must be positive")
        return cls(
            base_url=base_url,
            api_key=api_key,
            model=model,
            dimension=dimension,
            timeout_seconds=_env_float("EMBEDDING_TIMEOUT_SECONDS", 30.0),
        )
