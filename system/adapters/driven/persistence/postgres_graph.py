#!/usr/bin/env python3
"""Compatibility façade for PostgreSQL graph persistence capabilities."""

from __future__ import annotations

from typing import Any, Sequence
from uuid import UUID

import asyncpg

from adapters.driven.persistence.postgres_graph_extract_jobs import (
    PostgresGraphExtractJobRepository,
)
from adapters.driven.persistence.postgres_graph_outbox import (
    PostgresGraphOutboxRepository,
)
from adapters.driven.persistence.postgres_graph_query import (
    PostgresGraphQueryRepository,
)
from adapters.driven.persistence.postgres_graph_write import (
    PostgresGraphWriteRepository,
)
from ports.graph import (
    GraphEntity,
    GraphEntityCandidate,
    GraphExtractJob,
    GraphMemoryLink,
    GraphOutboxJob,
    GraphRelation,
    GraphRelationCandidate,
    MemoryGraphData,
)
from ports.memory import MemoryScope


class PostgresGraphRepository:
    """Preserve the aggregate GraphRepository API while delegating by capability."""

    def __init__(self, pool: asyncpg.Pool, *, default_max_attempts: int = 5) -> None:
        self._extract_jobs = PostgresGraphExtractJobRepository(pool)
        self._outbox = PostgresGraphOutboxRepository(pool)
        self._queries = PostgresGraphQueryRepository(pool)
        self._writes = PostgresGraphWriteRepository(
            pool, default_max_attempts=default_max_attempts
        )

    async def save_graph(
        self,
        *,
        scope: MemoryScope,
        entities: Sequence[GraphEntityCandidate],
        relations: Sequence[GraphRelationCandidate],
        links: Sequence[GraphMemoryLink],
        memory_ids: Sequence[UUID],
        subject_user_id: str | None = None,
    ) -> None:
        await self._writes.save_graph(
            scope=scope,
            entities=entities,
            relations=relations,
            links=links,
            memory_ids=memory_ids,
            subject_user_id=subject_user_id,
        )

    async def reset_memory_graph(
        self,
        scope: MemoryScope,
        memory_id: UUID,
        *,
        max_attempts: int | None = None,
    ) -> bool:
        return await self._writes.reset_memory_graph(
            scope, memory_id, max_attempts=max_attempts
        )

    async def memory_ids_without_outbox(
        self, scope: MemoryScope, memory_ids: Sequence[UUID]
    ) -> list[UUID]:
        return await self._extract_jobs.memory_ids_without_outbox(
            scope, memory_ids
        )

    async def enqueue_graph_extraction(
        self,
        *,
        scope: MemoryScope,
        user_id: str,
        memory_ids: Sequence[UUID],
        request_id: str | None = None,
        max_attempts: int = 5,
    ) -> int:
        return await self._extract_jobs.enqueue_graph_extraction(
            scope=scope,
            user_id=user_id,
            memory_ids=memory_ids,
            request_id=request_id,
            max_attempts=max_attempts,
        )

    async def claim_graph_extract_job(self) -> GraphExtractJob | None:
        return await self._extract_jobs.claim_graph_extract_job()

    async def mark_graph_extract_job_done(self, job_id: int) -> bool:
        return await self._extract_jobs.mark_graph_extract_job_done(job_id)

    async def fail_graph_extract_job(
        self, job_id: int, error_type: str, retry_delay_seconds: int
    ) -> str | None:
        return await self._extract_jobs.fail_graph_extract_job(
            job_id, error_type, retry_delay_seconds
        )

    async def requeue_graph_extract_processing(self) -> int:
        return await self._extract_jobs.requeue_graph_extract_processing()

    async def requeue_failed_graph_outbox(self) -> int:
        return await self._outbox.requeue_failed_graph_outbox()

    async def list_entities(
        self, scope: MemoryScope, limit: int = 100
    ) -> list[GraphEntity]:
        return await self._queries.list_entities(scope, limit)

    async def list_relations(
        self,
        scope: MemoryScope,
        limit: int = 100,
        include_inactive: bool = False,
    ) -> list[GraphRelation]:
        return await self._queries.list_relations(scope, limit, include_inactive)

    async def list_pending_relations(
        self, limit: int = 50
    ) -> list[dict[str, Any]]:
        return await self._queries.list_pending_relations(limit)

    async def review_relation(
        self, relation_id: UUID, *, approve: bool, reviewer: str
    ) -> bool:
        return await self._writes.review_relation(
            relation_id, approve=approve, reviewer=reviewer
        )

    async def claim_graph_outbox(self) -> GraphOutboxJob | None:
        return await self._outbox.claim_graph_outbox()

    async def get_memory_graph_data(
        self, scope: MemoryScope, memory_id: UUID
    ) -> MemoryGraphData:
        return await self._queries.get_memory_graph_data(scope, memory_id)

    async def mark_graph_outbox_done(self, job_id: int) -> bool:
        return await self._outbox.mark_graph_outbox_done(job_id)

    async def fail_graph_outbox(
        self, job_id: int, error_type: str, retry_delay_seconds: int
    ) -> str | None:
        return await self._outbox.fail_graph_outbox(
            job_id, error_type, retry_delay_seconds
        )

    async def requeue_graph_outbox_processing(self) -> int:
        return await self._outbox.requeue_graph_outbox_processing()

    async def search_seed_entities(
        self,
        scope: MemoryScope,
        user_id: str,
        terms: Sequence[str],
        limit: int = 5,
        *,
        subject_user_id: str | None = None,
        include_shared: bool = True,
    ) -> list[UUID]:
        return await self._queries.search_seed_entities(
            scope,
            user_id,
            terms,
            limit,
            subject_user_id=subject_user_id,
            include_shared=include_shared,
        )
