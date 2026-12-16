#!/usr/bin/env python3
# Inari · M1 对话链路运行参数
# 文件：system/shared/chat_settings.py
# 版本：随 Inari 仓库统一管理
# 依赖：dataclasses, os
# 联动：被 composition.bootstrap, composition.runtime, core.context.pipeline, tests.integration.test_chat_flow, tests.unit.test_context_pipeline, tests.unit.test_llm_unit 等 导入
# 层级：Shared — 配置与公共设施
"""M1 对话链路运行参数。

回复长度由提示词约束，不设置物理 max_tokens 上限。
"""

from __future__ import annotations

from dataclasses import dataclass
import os

DEFAULT_FALLBACK_REPLY = "我这边暂时有点问题，请稍后再试。"


# ============================================================================
# 1. 主要实现
# ============================================================================
def _env_int(name: str, default: int, minimum: int = 1) -> int:
    """_env_int：M1 对话链路运行参数的内部辅助操作。

    Args:
        name: 名称。（str）
        default: 参数。（int）
        minimum: 参数。（int）

    Returns:
        int。
    """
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


def _env_float(name: str, default: float) -> float:
    """_env_float：M1 对话链路运行参数的内部辅助操作。

    Args:
        name: 名称。（str）
        default: 参数。（float）

    Returns:
        float。
    """
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        value = float(raw)
    except ValueError as exc:
        raise RuntimeError(f"{name} must be a number") from exc
    return value


def _env_bool(name: str, default: bool) -> bool:
    """_env_bool：M1 对话链路运行参数的内部辅助操作。

    Args:
        name: 名称。（str）
        default: 参数。（bool）

    Returns:
        bool。
    """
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
class ChatRuntimeSettings:
    """ChatRuntimeSettings：M1 对话链路运行参数。"""
    fallback_reply: str = DEFAULT_FALLBACK_REPLY
    temperature: float = 0.7
    retry_attempts: int = 2
    extraction_enabled: bool = True
    query_rewrite_enabled: bool = True
    extraction_max_attempts: int = 3
    extraction_retry_base_seconds: int = 30
    job_poll_seconds: float = 2.0
    style_guard_enabled: bool = True
    style_rewrite_enabled: bool = True

    def __post_init__(self) -> None:
        """__post_init__：M1 对话链路运行参数的内部辅助操作。

        Returns:
            None。
        """
        if not self.fallback_reply.strip():
            raise ValueError("fallback_reply must be non-empty")
        if not 0.0 <= self.temperature <= 2.0:
            raise ValueError("temperature must be within [0, 2]")
        if self.retry_attempts < 1 or self.extraction_max_attempts < 1:
            raise ValueError("retry attempt counts must be positive")
        if self.extraction_retry_base_seconds < 0:
            raise ValueError("extraction_retry_base_seconds must be >= 0")
        if self.job_poll_seconds <= 0:
            raise ValueError("job_poll_seconds must be positive")

    @classmethod
    def from_env(cls) -> "ChatRuntimeSettings":
        """from_env：实现M1 对话链路运行参数对应逻辑。

        Returns:
            'ChatRuntimeSettings'。
        """
        fallback = os.getenv("CHAT_FALLBACK_REPLY", "").strip() or DEFAULT_FALLBACK_REPLY
        return cls(
            fallback_reply=fallback,
            temperature=_env_float("CHAT_TEMPERATURE", 0.7),
            retry_attempts=_env_int("LLM_RETRY_ATTEMPTS", 2),
            extraction_enabled=_env_bool("MEMORY_EXTRACTION_ENABLED", True),
            query_rewrite_enabled=_env_bool("MEMORY_QUERY_REWRITE_ENABLED", True),
            extraction_max_attempts=_env_int("EXTRACTION_MAX_ATTEMPTS", 3),
            extraction_retry_base_seconds=_env_int(
                "EXTRACTION_RETRY_BASE_SECONDS", 30, minimum=0
            ),
            job_poll_seconds=_env_float("JOB_POLL_SECONDS", 2.0),
            style_guard_enabled=_env_bool("STYLE_GUARD_ENABLED", True),
            style_rewrite_enabled=_env_bool("STYLE_REWRITE_ENABLED", True),
        )
