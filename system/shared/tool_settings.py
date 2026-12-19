#!/usr/bin/env python3
# Inari · M3 工具循环、超时与审批配置
# 文件：system/shared/tool_settings.py
# 版本：随 Inari 仓库统一管理
# 依赖：dataclasses, os
# 联动：被 composition.bootstrap, composition.runtime, core.tool_calling.runner, tests.integration.test_chat_flow, tests.integration.test_mcp_transport 等 导入
# 层级：Shared — 配置与公共设施
"""M3 工具循环、超时与审批配置。"""

from __future__ import annotations

from dataclasses import dataclass
import os


# ============================================================================
# 1. 主要实现
# ============================================================================
def _env_int(name: str, default: int, minimum: int) -> int:
    """_env_int：M3 工具循环、超时与审批配置的内部辅助操作。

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


def _env_float(name: str, default: float, minimum: float) -> float:
    """_env_float：M3 工具循环、超时与审批配置的内部辅助操作。

    Args:
        name: 名称。（str）
        default: 参数。（float）
        minimum: 参数。（float）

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
    if value < minimum:
        raise RuntimeError(f"{name} must be >= {minimum}")
    return value


def _env_bool(name: str, default: bool) -> bool:
    """_env_bool：M3 工具循环、超时与审批配置的内部辅助操作。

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
class ToolSettings:
    """ToolSettings：M3 工具循环、超时与审批配置。"""
    enabled: bool = True
    max_tool_rounds: int = 3
    max_calls_per_round: int = 8
    tool_timeout_seconds: float = 20.0
    total_timeout_seconds: float = 60.0
    approval_timeout_seconds: int = 300
    dangerous_approval_timeout_seconds: int = 60
    max_result_chars: int = 4000
    total_max_calls: int = 12
    rate_limit_per_minute: int = 30
    allowed_tools: frozenset[str] = frozenset()
    router_enabled: bool = True
    router_limit: int = 8
    router_min_tools: int = 12
    two_level_enabled: bool = False

    def __post_init__(self) -> None:
        """__post_init__：M3 工具循环、超时与审批配置的内部辅助操作。

        Returns:
            None。
        """
        if self.max_tool_rounds < 1 or self.max_calls_per_round < 1:
            raise ValueError("tool round/call limits must be >= 1")
        if self.tool_timeout_seconds <= 0 or self.total_timeout_seconds <= 0:
            raise ValueError("tool timeouts must be positive")
        if self.approval_timeout_seconds < 1:
            raise ValueError("approval_timeout_seconds must be >= 1")
        if self.dangerous_approval_timeout_seconds < 1:
            raise ValueError("dangerous_approval_timeout_seconds must be >= 1")
        if self.max_result_chars < 1:
            raise ValueError("max_result_chars must be >= 1")
        if self.total_max_calls < 1:
            raise ValueError("total_max_calls must be >= 1")
        if self.rate_limit_per_minute < 0:
            raise ValueError("rate_limit_per_minute must be >= 0")
        if self.router_limit < 1 or self.router_min_tools < 1:
            raise ValueError("router_limit/min_tools must be >= 1")

    @classmethod
    def from_env(cls) -> "ToolSettings":
        """from_env：实现M3 工具循环、超时与审批配置对应逻辑。

        Returns:
            'ToolSettings'。
        """
        return cls(
            enabled=_env_bool("TOOL_ENABLED", True),
            max_tool_rounds=_env_int("TOOL_MAX_ROUNDS", 3, minimum=1),
            max_calls_per_round=_env_int("TOOL_MAX_CALLS_PER_ROUND", 8, minimum=1),
            tool_timeout_seconds=_env_float("TOOL_TIMEOUT_SECONDS", 20.0, minimum=0.01),
            total_timeout_seconds=_env_float(
                "TOOL_TOTAL_TIMEOUT_SECONDS", 60.0, minimum=0.01
            ),
            approval_timeout_seconds=_env_int(
                "TOOL_APPROVAL_TIMEOUT_SECONDS", 300, minimum=1
            ),
            dangerous_approval_timeout_seconds=_env_int(
                "TOOL_DANGEROUS_APPROVAL_TIMEOUT_SECONDS", 60, minimum=1
            ),
            max_result_chars=_env_int("TOOL_MAX_RESULT_CHARS", 4000, minimum=1),
            total_max_calls=_env_int("TOOL_TOTAL_MAX_CALLS", 12, minimum=1),
            rate_limit_per_minute=_env_int("TOOL_RATE_LIMIT_PER_MINUTE", 30, minimum=0),
            allowed_tools=frozenset(
                part.strip()
                for part in os.getenv("TOOL_ALLOWED_TOOLS", "").split(",")
                if part.strip()
            ),
            router_enabled=_env_bool("TOOL_ROUTER_ENABLED", True),
            router_limit=_env_int("TOOL_ROUTER_LIMIT", 8, minimum=1),
            router_min_tools=_env_int("TOOL_ROUTER_MIN_TOOLS", 12, minimum=1),
            two_level_enabled=_env_bool("TOOL_TWO_LEVEL_ENABLED", False),
        )
