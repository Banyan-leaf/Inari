"""记忆检索与上下文注入参数，全部允许环境变量覆盖。"""

from __future__ import annotations

from dataclasses import dataclass
import os


def _env_int(name: str, default: int, minimum: int = 1) -> int:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise RuntimeError(f"{name} must be an integer") from exc
    if value < minimum:
        raise RuntimeError(f"{name} must be >= {minimum}")
    return value


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    normalized = raw.strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    raise RuntimeError(f"{name} must be a boolean")


@dataclass(frozen=True, slots=True)
class MemorySettings:
    top_k: int = 5
    candidate_limit: int = 20
    rrf_k: int = 60
    keyword_max_terms: int = 12
    recent_messages: int = 8
    memory_max_chars: int = 120
    max_memory_block_chars: int = 900
    max_memory_tokens: int = 600
    summary_max_chars: int = 300
    summary_enabled: bool = True
    summary_every_messages: int = 6

    def __post_init__(self) -> None:
        if self.top_k < 1:
            raise ValueError("top_k must be >= 1")
        if self.candidate_limit < self.top_k:
            raise ValueError("candidate_limit must be >= top_k")
        if self.rrf_k < 0:
            raise ValueError("rrf_k must be >= 0")
        if self.keyword_max_terms < 1:
            raise ValueError("keyword_max_terms must be >= 1")
        if self.recent_messages < 0:
            raise ValueError("recent_messages must be >= 0")
        if self.memory_max_chars < 1 or self.max_memory_block_chars < 1:
            raise ValueError("memory char budgets must be positive")
        if self.max_memory_tokens < 1 or self.summary_max_chars < 1:
            raise ValueError("memory token/summary budgets must be positive")
        if self.summary_every_messages < 1:
            raise ValueError("summary_every_messages must be >= 1")

    @classmethod
    def from_env(cls) -> "MemorySettings":
        return cls(
            top_k=_env_int("MEMORY_TOP_K", 5),
            candidate_limit=_env_int("MEMORY_CANDIDATE_LIMIT", 20),
            rrf_k=_env_int("MEMORY_RRF_K", 60, minimum=0),
            keyword_max_terms=_env_int("MEMORY_KEYWORD_MAX_TERMS", 12),
            recent_messages=_env_int("MEMORY_RECENT_MESSAGES", 8, minimum=0),
            memory_max_chars=_env_int("MEMORY_MAX_CHARS_PER_ITEM", 120),
            max_memory_block_chars=_env_int("MEMORY_MAX_BLOCK_CHARS", 900),
            max_memory_tokens=_env_int("MEMORY_MAX_TOKENS", 600),
            summary_max_chars=_env_int("SUMMARY_MAX_CHARS", 300),
            summary_enabled=_env_bool("SUMMARY_ENABLED", True),
            summary_every_messages=_env_int("SUMMARY_UPDATE_EVERY_MESSAGES", 6),
        )
