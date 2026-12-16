"""M2 图谱端口：PG 真相源、Neo4j 投影与图上下文的抽象。"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Awaitable, Callable, Protocol, Sequence
from uuid import UUID

from ports.memory import MemoryRecord, MemoryScope

GraphUsageCallback = Callable[..., Awaitable[None]]


@dataclass(frozen=True, slots=True)
class GraphEntity:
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


@dataclass(frozen=True, slots=True)
class GraphRelation:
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


@dataclass(frozen=True, slots=True)
class GraphTriple:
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
    key: str
    entity_type: str
    name: str
    aliases: tuple[str, ...] = ()
    properties: dict[str, Any] = field(default_factory=dict)
    confidence: float = 0.8
    match_aliases: bool = True


@dataclass(frozen=True, slots=True)
class GraphRelationCandidate:
    source_key: str
    relation_type: str
    target_key: str
    confidence: float
    memory_id: UUID
    is_active: bool = True


@dataclass(frozen=True, slots=True)
class GraphMemoryLink:
    entity_key: str
    memory_id: UUID
    confidence: float = 0.8


@dataclass(frozen=True, slots=True)
class MemoryGraphData:
    memory_id: UUID
    memory_active: bool
    entities: tuple[GraphEntity, ...] = ()
    relations: tuple[GraphRelation, ...] = ()
    about_entity_ids: tuple[UUID, ...] = ()


@dataclass(frozen=True, slots=True)
class GraphExtractJob:
    id: int
    memory_id: UUID
    scope: MemoryScope
    user_id: str
    request_id: str | None
    attempts: int
    max_attempts: int


@dataclass(frozen=True, slots=True)
class GraphOutboxJob:
    id: int
    memory_id: UUID
    scope: MemoryScope
    attempts: int
    max_attempts: int


class GraphRepository(Protocol):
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

    async def requeue_failed_graph_outbox(self) -> int: ...

    async def save_graph(
        self,
        *,
        scope: MemoryScope,
        entities: Sequence[GraphEntityCandidate],
        relations: Sequence[GraphRelationCandidate],
        links: Sequence[GraphMemoryLink],
        memory_ids: Sequence[UUID],
    ) -> None: ...

    async def list_pending_relations(self, limit: int = 50) -> list[dict]: ...

    async def review_relation(
        self, relation_id: UUID, *, approve: bool, reviewer: str
    ) -> bool: ...

    async def claim_graph_outbox(self) -> GraphOutboxJob | None: ...

    async def get_memory_graph_data(
        self, scope: MemoryScope, memory_id: UUID
    ) -> MemoryGraphData: ...

    async def mark_graph_outbox_done(self, job_id: int) -> bool: ...

    async def fail_graph_outbox(
        self, job_id: int, error_type: str, retry_delay_seconds: int
    ) -> str | None: ...

    async def requeue_graph_outbox_processing(self) -> int: ...

    async def search_seed_entities(
        self,
        scope: MemoryScope,
        user_id: str,
        terms: Sequence[str],
        limit: int = 5,
    ) -> list[UUID]: ...


class GraphStore(Protocol):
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
    ) -> list[GraphTriple]: ...

    async def close(self) -> None: ...


class GraphContextProvider(Protocol):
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
