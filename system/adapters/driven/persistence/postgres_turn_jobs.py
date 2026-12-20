"""PostgreSQL turn-job queue repository."""

from __future__ import annotations

import asyncpg

from ports.memory import MemoryScope, TurnJob


def _row_to_turn_job(row: asyncpg.Record) -> TurnJob:
    return TurnJob(
        id=int(row["id"]),
        request_id=row["request_id"],
        scope=MemoryScope(type=row["scope_type"], id=row["scope_id"]),
        user_id=str(row["user_id"]),
        user_message_id=int(row["user_message_id"]),
        assistant_message_id=int(row["assistant_message_id"]),
        attempts=int(row["attempts"]),
        max_attempts=int(row["max_attempts"]),
    )


def _updated_count(status: str) -> int:
    try:
        return int(status.rsplit(" ", 1)[-1])
    except (ValueError, IndexError):
        return 0


class PostgresTurnJobRepository:
    """Own turn-job enqueue, claim and retry state transitions."""

    def __init__(self, pool: asyncpg.Pool) -> None:
        self._pool = pool

    async def enqueue_turn_job(
        self,
        *,
        scope: MemoryScope,
        user_id: str,
        user_message_id: int,
        assistant_message_id: int,
        request_id: str | None = None,
        max_attempts: int = 3,
    ) -> int | None:
        job_id = await self._pool.fetchval(
            """
            INSERT INTO turn_jobs
                (request_id, scope_type, scope_id, user_id,
                 user_message_id, assistant_message_id, max_attempts)
            VALUES ($1, $2, $3, $4, $5, $6, $7)
            ON CONFLICT (user_message_id, assistant_message_id) DO NOTHING
            RETURNING id
            """,
            request_id,
            scope.type,
            scope.id,
            user_id,
            user_message_id,
            assistant_message_id,
            max(1, int(max_attempts)),
        )
        return int(job_id) if job_id is not None else None

    async def claim_turn_job(self) -> TurnJob | None:
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                row = await conn.fetchrow(
                    """
                    SELECT id, request_id, scope_type, scope_id, user_id,
                           user_message_id, assistant_message_id, attempts, max_attempts
                    FROM turn_jobs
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
                    "UPDATE turn_jobs SET status = 'processing', updated_at = now() WHERE id = $1",
                    row["id"],
                )
                return _row_to_turn_job(row)

    async def mark_turn_job_done(self, job_id: int) -> bool:
        status = await self._pool.execute(
            """
            UPDATE turn_jobs
            SET status = 'done', updated_at = now()
            WHERE id = $1 AND status = 'processing'
            """,
            job_id,
        )
        return status.endswith(" 1")

    async def fail_turn_job(
        self,
        job_id: int,
        error_type: str,
        retry_delay_seconds: int,
    ) -> str | None:
        row = await self._pool.fetchrow(
            """
            UPDATE turn_jobs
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

    async def requeue_processing_jobs(self) -> int:
        status = await self._pool.execute(
            """
            UPDATE turn_jobs
            SET status = 'pending', updated_at = now()
            WHERE status = 'processing'
            """
        )
        return _updated_count(status)
