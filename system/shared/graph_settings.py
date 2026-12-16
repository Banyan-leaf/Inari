#!/usr/bin/env python3
# Inari · M2 图谱抽取、检索与 outbox 参数
# 文件：system/shared/graph_settings.py
# 版本：随 Inari 仓库统一管理
# 依赖：dataclasses, os
# 联动：被 composition.bootstrap, composition.runtime, scripts.backfill_graph, scripts.rebuild_graph_projection, tests.integration.test_graph_flow, units.GraphUnit.service 导入
# 层级：Shared — 配置与公共设施
"""M2 图谱抽取、检索与 outbox 参数。"""

from __future__ import annotations

from dataclasses import dataclass
import os


# ============================================================================
# 1. 主要实现
# ============================================================================
def _env_int(name: str, default: int, minimum: int) -> int:
    """_env_int：M2 图谱抽取、检索与 outbox 参数的内部辅助操作。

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
    """_env_float：M2 图谱抽取、检索与 outbox 参数的内部辅助操作。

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
    """_env_bool：M2 图谱抽取、检索与 outbox 参数的内部辅助操作。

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
class GraphSettings:
    """GraphSettings：M2 图谱抽取、检索与 outbox 参数。"""
    enabled: bool = True
    max_hops: int = 2
    max_edges: int = 15
    max_seed_entities: int = 5
    min_relation_confidence: float = 0.45
    query_timeout_seconds: float = 3.0
    outbox_max_attempts: int = 5
    outbox_retry_base_seconds: int = 30
    extract_max_attempts: int = 5
    extract_retry_base_seconds: int = 30
    reconnect_interval_seconds: float = 30.0

    def __post_init__(self) -> None:
        """__post_init__：M2 图谱抽取、检索与 outbox 参数的内部辅助操作。

        Returns:
            None。
        """
        if self.max_hops not in (1, 2):
            raise ValueError("max_hops must be 1 or 2")
        if self.max_edges < 1 or self.max_seed_entities < 1:
            raise ValueError("max_edges and max_seed_entities must be >= 1")
        if not 0.0 <= self.min_relation_confidence <= 1.0:
            raise ValueError("min_relation_confidence must be within [0, 1]")
        if self.query_timeout_seconds <= 0:
            raise ValueError("query_timeout_seconds must be positive")
        if self.outbox_max_attempts < 1:
            raise ValueError("outbox_max_attempts must be >= 1")
        if self.outbox_retry_base_seconds < 0:
            raise ValueError("outbox_retry_base_seconds must be >= 0")
        if self.extract_max_attempts < 1:
            raise ValueError("extract_max_attempts must be >= 1")
        if self.extract_retry_base_seconds < 0:
            raise ValueError("extract_retry_base_seconds must be >= 0")
        if self.reconnect_interval_seconds <= 0:
            raise ValueError("reconnect_interval_seconds must be positive")

    @classmethod
    def from_env(cls) -> "GraphSettings":
        """from_env：实现M2 图谱抽取、检索与 outbox 参数对应逻辑。

        Returns:
            'GraphSettings'。
        """
        return cls(
            enabled=_env_bool("GRAPH_ENABLED", True),
            max_hops=_env_int("GRAPH_MAX_HOPS", 2, minimum=1),
            max_edges=_env_int("GRAPH_MAX_EDGES", 15, minimum=1),
            max_seed_entities=_env_int("GRAPH_MAX_SEED_ENTITIES", 5, minimum=1),
            min_relation_confidence=_env_float(
                "GRAPH_MIN_RELATION_CONFIDENCE", 0.45, minimum=0.0
            ),
            query_timeout_seconds=_env_float(
                "GRAPH_QUERY_TIMEOUT_SECONDS", 3.0, minimum=0.01
            ),
            outbox_max_attempts=_env_int("GRAPH_OUTBOX_MAX_ATTEMPTS", 5, minimum=1),
            outbox_retry_base_seconds=_env_int(
                "GRAPH_OUTBOX_RETRY_BASE_SECONDS", 30, minimum=0
            ),
            extract_max_attempts=_env_int("GRAPH_EXTRACT_MAX_ATTEMPTS", 5, minimum=1),
            extract_retry_base_seconds=_env_int(
                "GRAPH_EXTRACT_RETRY_BASE_SECONDS", 30, minimum=0
            ),
            reconnect_interval_seconds=_env_float(
                "GRAPH_RECONNECT_INTERVAL_SECONDS", 30.0, minimum=0.01
            ),
        )
