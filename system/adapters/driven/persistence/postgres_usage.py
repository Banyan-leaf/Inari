"""PostgreSQL retrieval and LLM usage logging repository."""

from __future__ import annotations

import json
from typing import Any
from uuid import UUID

import asyncpg

from ports.memory import LlmUsageRecord, MemoryScope


class PostgresUsageRepository:
    """Persist observability events independently from memory mutations."""

    def __init__(self, pool: asyncpg.Pool) -> None:
        self._pool = pool

    async def log_retrieval(
        self,
        *,
        scope: MemoryScope,
        query_text: str,
        memory_ids: list[UUID],
        scores: dict[str, Any],
        injected_tokens: int,
        request_id: str | None = None,
    ) -> None:
        await self._pool.execute(
            """
            INSERT INTO retrieval_logs
                (scope_type, scope_id, query_text, memory_ids, scores,
                 injected_tokens, request_id)
            VALUES ($1, $2, $3, $4::uuid[], $5::jsonb, $6, $7)
            """,
            scope.type,
            scope.id,
            query_text,
            memory_ids,
            json.dumps(scores, ensure_ascii=False, sort_keys=True),
            max(0, int(injected_tokens)),
            request_id,
        )

    async def log_llm_usage(self, record: LlmUsageRecord) -> None:
        await self._pool.execute(
            """
            INSERT INTO llm_usage_logs
                (request_id, scope_type, scope_id, stage, model,
                 prompt_tokens, completion_tokens, reasoning_tokens,
                 total_tokens, latency_ms, success, error_type)
            VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12)
            """,
            record.request_id,
            record.scope.type,
            record.scope.id,
            record.stage,
            record.model,
            max(0, int(record.prompt_tokens)),
            max(0, int(record.completion_tokens)),
            max(0, int(record.reasoning_tokens)),
            max(0, int(record.total_tokens)),
            max(0, int(record.latency_ms)),
            bool(record.success),
            record.error_type,
        )
