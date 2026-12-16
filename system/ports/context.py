#!/usr/bin/env python3
# Inari · 上下文/查询改写/检索端口
# 文件：system/ports/context.py
# 版本：随 Inari 仓库统一管理
# 依赖：dataclasses, ports.memory, typing
# 联动：被 core.context.pipeline, tests.unit.test_context_pipeline, units.MemoryUnit.query_rewrite 导入
# 层级：L0 — Ports
"""上下文/查询改写/检索端口。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol, Sequence

from ports.memory import HybridMemoryHit, MemoryScope, StoredMessage


# ============================================================================
# 1. 主要实现
# ============================================================================
@dataclass(frozen=True, slots=True)
class RewrittenQuery:
    """RewrittenQuery：上下文/查询改写/检索端口。"""
    query: str
    keywords: tuple[str, ...]
    usage: Any | None = None
    latency_ms: int = 0


class QueryRewriter(Protocol):
    """QueryRewriter：上下文/查询改写/检索端口的端口/协议接口。"""
    async def rewrite(
        self, current_text: str, history: Sequence[StoredMessage]
    ) -> RewrittenQuery: ...


class MemoryRetriever(Protocol):
    """MemoryRetriever：上下文/查询改写/检索端口的端口/协议接口。"""
    async def retrieve(
        self,
        scope: MemoryScope,
        query_text: str,
        *,
        query_embedding: list[float] | None = None,
        query_embedding_model: str | None = None,
        keywords: Sequence[str] | None = None,
        top_n: int | None = None,
    ) -> list[HybridMemoryHit]: ...
