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
from typing import Any, Protocol, Sequence, TypedDict
from uuid import UUID

from ports.memory import HybridMemoryHit, MemoryScope, MemoryStore, StoredMessage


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
        subject_user_id: str | None = None,
        include_shared: bool = True,
    ) -> list[HybridMemoryHit]: ...


@dataclass(frozen=True, slots=True)
class ContextBundle:
    """已按预算组装的对话上下文。"""

    recent_messages: tuple[StoredMessage, ...]
    memories: tuple[HybridMemoryHit, ...]
    summary: str | None
    memory_block: str
    memory_ids: tuple[UUID, ...]
    estimated_tokens: int


class ContextBuilder(Protocol):
    """把历史、命中记忆和摘要组装为预算内上下文。"""

    def build(
        self,
        recent_messages: Sequence[StoredMessage],
        hits: Sequence[HybridMemoryHit],
        summary: str | None = None,
        current_user_id: str | None = None,
    ) -> ContextBundle: ...


class IdentityMatch(TypedDict, total=False):
    subject_user_id: str
    alias: str
    qq_nickname: str
    group_cards: str
    source: str
    confidence: float


class IdentityContextStore(Protocol):
    """解析消息中已知身份称呼的最小出站端口。"""

    async def resolve_identity_mentions(
        self, text: str, limit: int = 8
    ) -> list[IdentityMatch]: ...


class CrossScopeContextStore(Protocol):
    """读取当前用户其他会话上下文的最小出站端口。"""

    async def list_user_memory_scopes(
        self, user_id: str
    ) -> list[MemoryScope]: ...

    async def recent_user_messages_excluding_scope(
        self, user_id: str, scope: MemoryScope, limit: int = 12
    ) -> list[StoredMessage]: ...

    async def recent_group_messages_for_user(
        self, user_id: str, limit: int = 12
    ) -> list[StoredMessage]: ...


class ChatContextStore(
    MemoryStore, IdentityContextStore, CrossScopeContextStore, Protocol
):
    """对话上下文管线所需能力的显式聚合端口。"""
