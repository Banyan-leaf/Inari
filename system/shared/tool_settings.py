"""M3 工具循环、超时与审批配置。"""

from __future__ import annotations

from dataclasses import dataclass
import os


def _env_int(name: str, default: int, minimum: int) -> int:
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

    def __post_init__(self) -> None:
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

    @classmethod
    def from_env(cls) -> "ToolSettings":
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
        )
