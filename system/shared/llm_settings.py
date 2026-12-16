#!/usr/bin/env python3
# Inari · DeepSeek 在线模型配置；密钥字段不进 repr
# 文件：system/shared/llm_settings.py
# 版本：随 Inari 仓库统一管理
# 依赖：dataclasses, os
# 联动：被 adapters.driven.ai.deepseek, composition.bootstrap, composition.runtime, scripts.backfill_graph, scripts.eval_memory, scripts.rebuild_graph_projection 等 导入
# 层级：Shared — 配置与公共设施
"""DeepSeek 在线模型配置；密钥字段不进 repr。"""

from __future__ import annotations

from dataclasses import dataclass, field
import os


# ============================================================================
# 1. 主要实现
# ============================================================================
def _env_float(name: str, default: float) -> float:
    """_env_float：DeepSeek 在线模型配置；密钥字段不进 repr的内部辅助操作。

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
    if value <= 0:
        raise RuntimeError(f"{name} must be positive")
    return value


@dataclass(frozen=True, slots=True)
class DeepSeekSettings:
    """DeepSeekSettings：DeepSeek 在线模型配置；密钥字段不进 repr。"""
    base_url: str
    api_key: str = field(repr=False)
    chat_model: str
    utility_model: str
    timeout_seconds: float = 45.0
    reasoning_effort: str = "high"

    def __post_init__(self) -> None:
        if self.reasoning_effort not in {"low", "medium", "high"}:
            raise ValueError("reasoning_effort must be low, medium or high")

    @classmethod
    def from_env(cls) -> "DeepSeekSettings | None":
        """from_env：实现DeepSeek 在线模型配置；密钥字段不进 repr对应逻辑。

        Returns:
            'DeepSeekSettings | None'。
        """
        api_key = os.getenv("DEEPSEEK_API_KEY", "").strip()
        if not api_key:
            return None
        base_url = os.getenv("DEEPSEEK_BASE_URL", "https://api.deepseek.com").strip().rstrip("/")
        if not base_url:
            raise RuntimeError("DEEPSEEK_BASE_URL must be non-empty")
        reasoning_effort = os.getenv("DEEPSEEK_REASONING_EFFORT", "high").strip().lower()
        if reasoning_effort not in {"low", "medium", "high"}:
            raise RuntimeError("DEEPSEEK_REASONING_EFFORT must be low, medium or high")
        return cls(
            base_url=base_url,
            api_key=api_key,
            chat_model=os.getenv("DEEPSEEK_CHAT_MODEL", "deepseek-flash").strip(),
            utility_model=os.getenv("DEEPSEEK_UTILITY_MODEL", "deepseek-flash").strip(),
            timeout_seconds=_env_float("DEEPSEEK_TIMEOUT_SECONDS", 45.0),
            reasoning_effort=reasoning_effort,
        )
