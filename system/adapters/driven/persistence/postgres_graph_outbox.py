"""PostgreSQL graph projection outbox queue."""

from __future__ import annotations

from typing import cast
from uuid import UUID

import asyncpg

from ports.graph import GraphOutboxJob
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


class PostgresGraphOutboxRepository:
    """Own graph projection claim, completion and retry transitions."""

    def __init__(self, pool: asyncpg.Pool) -> None:
        self._pool = pool

    async def requeue_failed_graph_outbox(self) -> int:
        status = await self._pool.execute(
            """
            UPDATE graph_outbox
            SET status = 'pending',
                attempts = 0,
                next_retry_at = now(),
                last_error = NULL,
                updated_at = now()
            WHERE status = 'failed'
            """
        )
        return _updated_count(status)

    async def claim_graph_outbox(self) -> GraphOutboxJob | None:
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                row = await conn.fetchrow(
                    """
                    SELECT id, memory_id, scope_type, scope_id, attempts, max_attempts
                    FROM graph_outbox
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
                    "UPDATE graph_outbox SET status = 'processing', updated_at = now() WHERE id = $1",
                    row["id"],
                )
                return GraphOutboxJob(
                    id=int(row["id"]),
                    memory_id=cast(UUID, row["memory_id"]),
                    scope=_scope_from_row(row),
                    attempts=int(row["attempts"]),
                    max_attempts=int(row["max_attempts"]),
                )

    async def mark_graph_outbox_done(self, job_id: int) -> bool:
        status = await self._pool.execute(
            """
            UPDATE graph_outbox
            SET status = 'done', updated_at = now()
            WHERE id = $1 AND status = 'processing'
            """,
            job_id,
        )
        return status.endswith(" 1")

    async def fail_graph_outbox(
        self, job_id: int, error_type: str, retry_delay_seconds: int
    ) -> str | None:
        row = await self._pool.fetchrow(
            """
            UPDATE graph_outbox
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

    async def requeue_graph_outbox_processing(self) -> int:
        status = await self._pool.execute(
            """
            UPDATE graph_outbox
            SET status = 'pending', updated_at = now()
            WHERE status = 'processing'
            """
        )
        return _updated_count(status)
