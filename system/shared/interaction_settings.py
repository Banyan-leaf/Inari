"""对话触发节流配置：防抖、冷却、单群串行。"""

from __future__ import annotations

from dataclasses import dataclass
import os


def _env_float(name: str, default: float) -> float:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        value = float(raw)
    except ValueError as exc:
        raise RuntimeError(f"{name} must be a number") from exc
    if value < 0:
        raise RuntimeError(f"{name} must be >= 0")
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
class InteractionSettings:
    debounce_seconds: float = 1.5
    cooldown_seconds: float = 10.0
    group_serialize: bool = True

    def __post_init__(self) -> None:
        if self.debounce_seconds < 0 or self.cooldown_seconds < 0:
            raise ValueError("debounce_seconds and cooldown_seconds must be >= 0")

    @classmethod
    def from_env(cls) -> "InteractionSettings":
        return cls(
            debounce_seconds=_env_float("CHAT_DEBOUNCE_SECONDS", 1.5),
            cooldown_seconds=_env_float("CHAT_COOLDOWN_SECONDS", 10.0),
            group_serialize=_env_bool("CHAT_GROUP_SERIALIZE", True),
        )
