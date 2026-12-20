#!/usr/bin/env python3
# Inari · M2 图谱端口：PG 真相源、Neo4j 投影与图上下文的抽象
# 文件：system/ports/db/graph.py
# 版本：随 Inari 仓库统一管理
# 依赖：dataclasses, datetime, ports.memory, typing, uuid
# 联动：被 ports.graph 导入
# 层级：L0 — Ports
"""M2 图谱端口：PG 真相源、Neo4j 投影与图上下文的抽象。"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Awaitable, Callable, Protocol, Sequence
from uuid import UUID

from ports.memory import MemoryRecord, MemoryScope

GraphUsageCallback = Callable[..., Awaitable[None]]


# ============================================================================
# 1. 主要实现
# ============================================================================
@dataclass(frozen=True, slots=True)
class GraphEntity:
    """GraphEntity：M2 图谱端口：PG 真相源、Neo4j 投影与图上下文的抽象。"""
    id: UUID
    scope: MemoryScope
    entity_type: str
    name: str
    normalized_key: str
    aliases: tuple[str, ...]
    properties: dict[str, Any]
    confidence: float
    is_active: bool
    created_at: datetime
    updated_at: datetime
    subject_user_id: str | None = None


@dataclass(frozen=True, slots=True)
class GraphRelation:
    """GraphRelation：M2 图谱端口：PG 真相源、Neo4j 投影与图上下文的抽象。"""
    id: UUID
    scope: MemoryScope
    source_entity_id: UUID
    target_entity_id: UUID
    relation_type: str
    confidence: float
    source_memory_id: UUID | None
    is_active: bool
    valid_from: datetime
    valid_to: datetime | None
    created_at: datetime
    updated_at: datetime
    review_status: str = "active"
    subject_user_id: str | None = None


@dataclass(frozen=True, slots=True)
class GraphTriple:
    """GraphTriple：M2 图谱端口：PG 真相源、Neo4j 投影与图上下文的抽象。"""
    source_id: UUID
    source_name: str
    source_type: str
    relation_type: str
    target_id: UUID
    target_name: str
    target_type: str
    confidence: float
    relation_id: UUID | None = None


@dataclass(frozen=True, slots=True)
class GraphEntityCandidate:
    """GraphEntityCandidate：M2 图谱端口：PG 真相源、Neo4j 投影与图上下文的抽象。"""
    key: str
    entity_type: str
    name: str
    aliases: tuple[str, ...] = ()
    properties: dict[str, Any] = field(default_factory=dict[str, Any])
    confidence: float = 0.8
    match_aliases: bool = True


@dataclass(frozen=True, slots=True)
class GraphRelationCandidate:
    """GraphRelationCandidate：M2 图谱端口：PG 真相源、Neo4j 投影与图上下文的抽象。"""
    source_key: str
    relation_type: str
    target_key: str
    confidence: float
    memory_id: UUID
    is_active: bool = True


@dataclass(frozen=True, slots=True)
class GraphMemoryLink:
    """GraphMemoryLink：M2 图谱端口：PG 真相源、Neo4j 投影与图上下文的抽象。"""
    entity_key: str
    memory_id: UUID
    confidence: float = 0.8


@dataclass(frozen=True, slots=True)
class MemoryGraphData:
    """MemoryGraphData：M2 图谱端口：PG 真相源、Neo4j 投影与图上下文的抽象。"""
    memory_id: UUID
    memory_active: bool
    entities: tuple[GraphEntity, ...] = ()
    relations: tuple[GraphRelation, ...] = ()
    about_entity_ids: tuple[UUID, ...] = ()


@dataclass(frozen=True, slots=True)
class GraphExtractJob:
    """GraphExtractJob：M2 图谱端口：PG 真相源、Neo4j 投影与图上下文的抽象。"""
    id: int
    memory_id: UUID
    scope: MemoryScope
    user_id: str
    request_id: str | None
    attempts: int
    max_attempts: int


@dataclass(frozen=True, slots=True)
class GraphOutboxJob:
    """GraphOutboxJob：M2 图谱端口：PG 真相源、Neo4j 投影与图上下文的抽象。"""
    id: int
    memory_id: UUID
    scope: MemoryScope
    attempts: int
    max_attempts: int


class GraphQueryRepository(Protocol):
    """Read-only PostgreSQL graph truth-source capabilities."""

    async def list_entities(
        self, scope: MemoryScope, limit: int = 100
    ) -> list[GraphEntity]: ...

    async def list_relations(
        self,
        scope: MemoryScope,
        limit: int = 100,
        include_inactive: bool = False,
    ) -> list[GraphRelation]: ...

    async def list_pending_relations(
        self, limit: int = 50
    ) -> list[dict[str, Any]]: ...

    async def get_memory_graph_data(
        self, scope: MemoryScope, memory_id: UUID
    ) -> MemoryGraphData: ...

    async def search_seed_entities(
        self,
        scope: MemoryScope,
        user_id: str,
        terms: Sequence[str],
        limit: int = 5,
        *,
        subject_user_id: str | None = None,
        include_shared: bool = True,
    ) -> list[UUID]: ...


class GraphExtractJobRepository(Protocol):
    """Graph extraction job queue and state transitions."""

    async def memory_ids_without_outbox(
        self, scope: MemoryScope, memory_ids: Sequence[UUID]
    ) -> list[UUID]: ...

    async def enqueue_graph_extraction(
        self,
        *,
        scope: MemoryScope,
        user_id: str,
        memory_ids: Sequence[UUID],
        request_id: str | None = None,
        max_attempts: int = 5,
    ) -> int: ...

    async def claim_graph_extract_job(self) -> GraphExtractJob | None: ...

    async def mark_graph_extract_job_done(self, job_id: int) -> bool: ...

    async def fail_graph_extract_job(
        self, job_id: int, error_type: str, retry_delay_seconds: int
    ) -> str | None: ...

    async def requeue_graph_extract_processing(self) -> int: ...


class GraphOutboxRepository(Protocol):
    """Graph projection outbox queue and state transitions."""

    async def requeue_failed_graph_outbox(self) -> int: ...

    async def claim_graph_outbox(self) -> GraphOutboxJob | None: ...

    async def mark_graph_outbox_done(self, job_id: int) -> bool: ...

    async def fail_graph_outbox(
        self, job_id: int, error_type: str, retry_delay_seconds: int
    ) -> str | None: ...

    async def requeue_graph_outbox_processing(self) -> int: ...


class GraphWriteRepository(Protocol):
    """Transactional graph save, reset and relation-review capabilities."""

    async def save_graph(
        self,
        *,
        scope: MemoryScope,
        entities: Sequence[GraphEntityCandidate],
        relations: Sequence[GraphRelationCandidate],
        links: Sequence[GraphMemoryLink],
        memory_ids: Sequence[UUID],
        subject_user_id: str | None = None,
    ) -> None: ...

    async def review_relation(
        self, relation_id: UUID, *, approve: bool, reviewer: str
    ) -> bool: ...

    async def reset_memory_graph(
        self,
        scope: MemoryScope,
        memory_id: UUID,
        *,
        max_attempts: int | None = None,
    ) -> bool: ...


class GraphRepository(
    GraphQueryRepository,
    GraphExtractJobRepository,
    GraphOutboxRepository,
    GraphWriteRepository,
    Protocol,
):
    """GraphRepository：M2 图谱端口：PG 真相源、Neo4j 投影与图上下文的抽象的端口/协议接口。"""
    pass

class GraphStore(Protocol):
    """GraphStore：M2 图谱端口：PG 真相源、Neo4j 投影与图上下文的抽象的端口/协议接口。"""
    async def ensure_schema(self) -> None: ...

    async def ping(self) -> None: ...

    async def sync_memory(
        self,
        *,
        scope: MemoryScope,
        memory_id: UUID,
        memory_active: bool,
        entities: Sequence[GraphEntity],
        relations: Sequence[GraphRelation],
        about_entity_ids: Sequence[UUID],
    ) -> None: ...

    async def query_neighbors(
        self,
        scope: MemoryScope,
        seed_entity_ids: Sequence[UUID],
        max_hops: int = 2,
        max_edges: int = 15,
        *,
        subject_user_id: str | None = None,
        include_shared: bool = True,
    ) -> list[GraphTriple]: ...

    async def close(self) -> None: ...


class GraphContextProvider(Protocol):
    """GraphContextProvider：M2 图谱端口：PG 真相源、Neo4j 投影与图上下文的抽象的端口/协议接口。"""
    async def retrieve_block(
        self,
        scope: MemoryScope,
        user_id: str,
        query_text: str,
        keywords: Sequence[str] | None = None,
    ) -> str: ...

    async def enqueue_memories(
        self,
        *,
        scope: MemoryScope,
        user_id: str,
        memories: Sequence[MemoryRecord],
        request_id: str | None = None,
    ) -> None: ...


class GraphMaintenancePort(Protocol):
    """记忆命令触发图谱维护时使用的最小端口。"""

    async def enqueue_memories(
        self,
        *,
        scope: MemoryScope,
        user_id: str,
        memories: Sequence[MemoryRecord],
        request_id: str | None = None,
    ) -> None: ...

    async def rebuild_memory(self, scope: MemoryScope, memory_id: UUID) -> bool: ...


class GraphMaintenanceRepository(Protocol):
    """管理台维护图谱真相源时依赖的 repository 能力。"""

    async def reset_memory_graph(
        self, scope: MemoryScope, memory_id: UUID, *, max_attempts: int = 5
    ) -> bool: ...

    async def list_pending_relations(
        self, limit: int = 50
    ) -> list[dict[str, Any]]: ...

    async def review_relation(
        self, relation_id: UUID, *, approve: bool, reviewer: str
    ) -> bool: ...
