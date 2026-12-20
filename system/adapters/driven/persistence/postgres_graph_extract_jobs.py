"""PostgreSQL graph-extraction job queue."""

from __future__ import annotations

from typing import Sequence, cast
from uuid import UUID

import asyncpg

from ports.graph import GraphExtractJob
from ports.memory import MemoryScope, ScopeType


def _updated_count(status: str) -> int:
    try:
        return int(status.rsplit(" ", 1)[-1])
    except (ValueError, IndexError):
        return 0


def _scope_from_row(row: asyncpg.Record) -> MemoryScope:
    return MemoryScope(
        type=cast(ScopeType, str(row["scope_type"])),
        id=str(row["scope_id"]),
    )


class PostgresGraphExtractJobRepository:
    """Own graph extraction enqueue, claim and retry transitions."""

    def __init__(self, pool: asyncpg.Pool) -> None:
        self._pool = pool

    async def memory_ids_without_outbox(
        self, scope: MemoryScope, memory_ids: Sequence[UUID]
    ) -> list[UUID]:
        ids = list(dict.fromkeys(memory_ids))
        if not ids:
            return []
        rows = await self._pool.fetch(
            """
            SELECT m.id
            FROM memories m
            WHERE m.scope_type = $1
              AND m.scope_id = $2
              AND m.is_active
              AND m.id = ANY($3::uuid[])
              AND NOT EXISTS (
                  SELECT 1 FROM graph_outbox o WHERE o.memory_id = m.id
              )
            ORDER BY m.created_at ASC
            """,
            scope.type,
            scope.id,
            ids,
        )
        return [cast(UUID, row["id"]) for row in rows]

    async def enqueue_graph_extraction(
        self,
        *,
        scope: MemoryScope,
        user_id: str,
        memory_ids: Sequence[UUID],
        request_id: str | None = None,
        max_attempts: int = 5,
    ) -> int:
        ids = list(dict.fromkeys(memory_ids))
        if not ids:
            return 0
        status = await self._pool.execute(
            """
            INSERT INTO graph_extract_jobs
                (memory_id, scope_type, scope_id, user_id, request_id,
                 status, attempts, max_attempts, next_retry_at, last_error)
            SELECT m.id, $2, $3, $4, $5, 'pending', 0, $6, now(), NULL
            FROM memories m
            WHERE m.scope_type = $2
              AND m.scope_id = $3
              AND m.is_active
              AND m.id = ANY($1::uuid[])
              AND NOT EXISTS (
                  SELECT 1 FROM graph_outbox o WHERE o.memory_id = m.id
              )
            ON CONFLICT (memory_id) DO UPDATE SET
                status = 'pending',
                attempts = 0,
                max_attempts = EXCLUDED.max_attempts,
                next_retry_at = now(),
                last_error = NULL,
                request_id = EXCLUDED.request_id,
                updated_at = now()
            WHERE graph_extract_jobs.status = 'failed'
            """,
            ids,
            scope.type,
            scope.id,
            user_id,
            request_id,
            max(1, int(max_attempts)),
        )
        return _updated_count(status)

    async def claim_graph_extract_job(self) -> GraphExtractJob | None:
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                row = await conn.fetchrow(
                    """
                    SELECT id, memory_id, scope_type, scope_id, user_id,
                           request_id, attempts, max_attempts
                    FROM graph_extract_jobs
                    WHERE status = 'pending'
                      AND next_retry_at <= now()
                    ORDER BY id ASC
                    FOR UPDATE SKIP LOCKED
                    LIMIT 1
                    """
                )
                if row is None:
                    return None
                await conn.execute(
                    "UPDATE graph_extract_jobs SET status = 'processing', updated_at = now() WHERE id = $1",
                    row["id"],
                )
                return GraphExtractJob(
                    id=int(row["id"]),
                    memory_id=cast(UUID, row["memory_id"]),
                    scope=_scope_from_row(row),
                    user_id=str(row["user_id"]),
                    request_id=row["request_id"],
                    attempts=int(row["attempts"]),
                    max_attempts=int(row["max_attempts"]),
                )

    async def mark_graph_extract_job_done(self, job_id: int) -> bool:
        status = await self._pool.execute(
            """
            UPDATE graph_extract_jobs
            SET status = 'done', updated_at = now()
            WHERE id = $1 AND status = 'processing'
            """,
            job_id,
        )
        return status.endswith(" 1")

    async def fail_graph_extract_job(
        self, job_id: int, error_type: str, retry_delay_seconds: int
    ) -> str | None:
        row = await self._pool.fetchrow(
            """
            UPDATE graph_extract_jobs
            SET attempts = attempts + 1,
                status = CASE WHEN attempts + 1 >= max_attempts THEN 'failed' ELSE 'pending' END,
                next_retry_at = CASE
                    WHEN attempts + 1 >= max_attempts THEN next_retry_at
                    ELSE now() + ($2 * interval '1 second')
                END,
                last_error = $3,
                updated_at = now()
            WHERE id = $1 AND status = 'processing'
            RETURNING status
            """,
            job_id,
            max(0, int(retry_delay_seconds)),
            error_type,
        )
        return str(row["status"]) if row is not None else None

    async def requeue_graph_extract_processing(self) -> int:
        status = await self._pool.execute(
            """
            UPDATE graph_extract_jobs
            SET status = 'pending', updated_at = now()
            WHERE status = 'processing'
            """
        )
        return _updated_count(status)
