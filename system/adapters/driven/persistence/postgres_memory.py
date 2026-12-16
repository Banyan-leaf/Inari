"""PostgreSQL 记忆仓储实现（asyncpg + pgvector + pg_trgm）。"""

from __future__ import annotations

import json
import math
from typing import Any
from uuid import UUID, uuid4

import asyncpg

from ports.memory import (
    ConversationSummary,
    LlmUsageRecord,
    MemoryRecord,
    MemoryScope,
    ScoredMemory,
    StoredMessage,
    TurnJob,
)

_MEMORY_COLUMNS = """
id, scope_type, scope_id, subject_user_id, kind, content, importance, confidence,
source_message_ids, valid_from, valid_to, is_active, metadata,
embedding_model, embedding_dim, created_at, updated_at, reasoning_content, superseded_by
"""

_MEMORY_COLUMNS_M = """
m.id, m.scope_type, m.scope_id, m.subject_user_id, m.kind, m.content,
m.importance, m.confidence, m.source_message_ids, m.valid_from, m.valid_to,
m.is_active, m.metadata, m.embedding_model, m.embedding_dim,
m.created_at, m.updated_at, m.reasoning_content, m.superseded_by
"""

_MESSAGE_COLUMNS = """
id, scope_type, scope_id, user_id, role, content, source_msg_id,
token_count, metadata, created_at, reasoning_content
"""


def _vector_literal(values: list[float]) -> str:
    if not values:
        raise ValueError("embedding must not be empty")
    parts: list[str] = []
    for value in values:
        number = float(value)
        if not math.isfinite(number):
            raise ValueError("embedding values must be finite")
        parts.append(f"{number:.8f}")
    return "[" + ",".join(parts) + "]"


def _jsonb(metadata: dict[str, Any] | None) -> str:
    return json.dumps(metadata or {}, ensure_ascii=False, sort_keys=True)


def _loads_json(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return value
    if isinstance(value, str) and value:
        loaded = json.loads(value)
        if isinstance(loaded, dict):
            return loaded
    return {}


def _scope_from_row(row: asyncpg.Record) -> MemoryScope:
    return MemoryScope(type=row["scope_type"], id=row["scope_id"])


def _row_to_message(row: asyncpg.Record) -> StoredMessage:
    return StoredMessage(
        id=int(row["id"]),
        scope=_scope_from_row(row),
        user_id=str(row["user_id"]),
        role=str(row["role"]),
        content=str(row["content"]),
        source_msg_id=row["source_msg_id"],
        token_count=row["token_count"],
        metadata=_loads_json(row["metadata"]),
        created_at=row["created_at"],
        reasoning_content=row["reasoning_content"],
    )


def _row_to_memory(row: asyncpg.Record) -> MemoryRecord:
    return MemoryRecord(
        id=row["id"],
        scope=_scope_from_row(row),
        subject_user_id=row["subject_user_id"],
        kind=str(row["kind"]),
        content=str(row["content"]),
        importance=float(row["importance"]),
        confidence=float(row["confidence"]),
        source_message_ids=tuple(int(v) for v in (row["source_message_ids"] or ())),
        valid_from=row["valid_from"],
        valid_to=row["valid_to"],
        is_active=bool(row["is_active"]),
        metadata=_loads_json(row["metadata"]),
        embedding_model=row["embedding_model"],
        embedding_dim=row["embedding_dim"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        reasoning_content=row["reasoning_content"],
        superseded_by=row["superseded_by"],
    )


def _row_to_summary(row: asyncpg.Record) -> ConversationSummary:
    return ConversationSummary(
        content=str(row["content"]),
        token_count=row["token_count"],
        through_message_id=row["through_message_id"],
    )


def _row_to_turn_job(row: asyncpg.Record) -> TurnJob:
    return TurnJob(
        id=int(row["id"]),
        request_id=row["request_id"],
        scope=_scope_from_row(row),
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


class PostgresMemoryStore:
    """每个查询都显式带 scope，避免跨群/私聊泄漏。"""

    def __init__(self, pool: asyncpg.Pool) -> None:
        self._pool = pool

    async def add_message(
        self,
        *,
        scope: MemoryScope,
        user_id: str,
        role: str,
        content: str,
        source_msg_id: int | None = None,
        token_count: int | None = None,
        metadata: dict[str, Any] | None = None,
        reasoning_content: str | None = None,
    ) -> StoredMessage:
        if not content.strip():
            raise ValueError("message content must not be empty")
        row = await self._pool.fetchrow(
            f"""
            INSERT INTO messages
                (scope_type, scope_id, user_id, role, content,
                 source_msg_id, token_count, metadata, reasoning_content)
            VALUES ($1, $2, $3, $4, $5, $6, $7, $8::jsonb, $9)
            RETURNING {_MESSAGE_COLUMNS}
            """,
            scope.type,
            scope.id,
            user_id,
            role,
            content,
            source_msg_id,
            token_count,
            _jsonb(metadata),
            reasoning_content,
        )
        return _row_to_message(row)

    async def recent_messages(
        self, scope: MemoryScope, limit: int = 8
    ) -> list[StoredMessage]:
        if limit <= 0:
            return []
        rows = await self._pool.fetch(
            f"""
            SELECT {_MESSAGE_COLUMNS}
            FROM messages
            WHERE scope_type = $1 AND scope_id = $2
            ORDER BY created_at DESC, id DESC
            LIMIT $3
            """,
            scope.type,
            scope.id,
            limit,
        )
        return [_row_to_message(row) for row in reversed(rows)]

    async def add_memory(
        self,
        *,
        scope: MemoryScope,
        content: str,
        kind: str = "fact",
        subject_user_id: str | None = None,
        embedding: list[float] | None = None,
        embedding_model: str | None = None,
        importance: float = 0.5,
        confidence: float = 0.5,
        source_message_ids: list[int] | None = None,
        metadata: dict[str, Any] | None = None,
        reasoning_content: str | None = None,
    ) -> MemoryRecord:
        if not content.strip():
            raise ValueError("memory content must not be empty")
        if not 0.0 <= importance <= 1.0:
            raise ValueError("importance must be within [0, 1]")
        if not 0.0 <= confidence <= 1.0:
            raise ValueError("confidence must be within [0, 1]")

        embedding_literal: str | None = None
        embedding_dim: int | None = None
        if embedding is not None:
            if not embedding:
                embedding = None
            else:
                embedding_literal = _vector_literal(embedding)
                embedding_dim = len(embedding)
                if not embedding_model:
                    raise ValueError("embedding_model is required with embedding")

        row = await self._pool.fetchrow(
            f"""
            INSERT INTO memories
                (id, scope_type, scope_id, subject_user_id, kind, content,
                 embedding, embedding_model, embedding_dim, importance, confidence,
                 source_message_ids, metadata, reasoning_content)
            VALUES ($1, $2, $3, $4, $5, $6, $7::vector, $8, $9, $10, $11,
                    $12::bigint[], $13::jsonb, $14)
            RETURNING {_MEMORY_COLUMNS}
            """,
            uuid4(),
            scope.type,
            scope.id,
            subject_user_id,
            kind,
            content,
            embedding_literal,
            embedding_model if embedding_literal else None,
            embedding_dim,
            importance,
            confidence,
            [int(v) for v in (source_message_ids or [])],
            _jsonb(metadata),
            reasoning_content,
        )
        return _row_to_memory(row)

    async def find_exact_memory(
        self, scope: MemoryScope, content: str
    ) -> MemoryRecord | None:
        row = await self._pool.fetchrow(
            f"""
            SELECT {_MEMORY_COLUMNS}
            FROM memories
            WHERE scope_type = $1
              AND scope_id = $2
              AND is_active
              AND content = $3
            ORDER BY created_at DESC
            LIMIT 1
            """,
            scope.type,
            scope.id,
            content,
        )
        return _row_to_memory(row) if row is not None else None

    async def vector_search(
        self,
        scope: MemoryScope,
        embedding: list[float],
        limit: int = 20,
        embedding_model: str | None = None,
    ) -> list[ScoredMemory]:
        if limit <= 0:
            return []
        vector = _vector_literal(embedding)
        vector_dim = len(embedding)
        # 与 HNSW 表达式索引 ((embedding::vector(N)) vector_cosine_ops) 对齐。
        distance = f"(embedding::vector({vector_dim}) <=> $3::vector({vector_dim}))"
        args: list[Any] = [scope.type, scope.id, vector, vector_dim]
        model_filter = ""
        if embedding_model:
            args.append(embedding_model)
            model_filter = f" AND embedding_model = ${len(args)}"

        limit_placeholder = f"${len(args) + 1}"
        args.append(limit)
        rows = await self._pool.fetch(
            f"""
            SELECT {_MEMORY_COLUMNS},
                   1 - {distance} AS score
            FROM memories
            WHERE scope_type = $1
              AND scope_id = $2
              AND is_active
              AND embedding IS NOT NULL
              AND embedding_dim = $4
              {model_filter}
            ORDER BY {distance} ASC
            LIMIT {limit_placeholder}
            """,
            *args,
        )
        return [
            ScoredMemory(memory=_row_to_memory(row), score=float(row["score"]))
            for row in rows
        ]

    async def keyword_search(
        self,
        scope: MemoryScope,
        keywords: list[str],
        limit: int = 20,
    ) -> list[ScoredMemory]:
        if limit <= 0:
            return []
        terms = [term.strip() for term in keywords if term and term.strip()]
        if not terms:
            return []

        rows = await self._pool.fetch(
            f"""
            SELECT {_MEMORY_COLUMNS_M},
                   MAX(
                       CASE
                           WHEN position(lower(terms.term) in lower(m.content)) > 0
                               THEN 1.0
                           ELSE similarity(m.content, terms.term)
                       END
                   ) AS score
            FROM memories m
            CROSS JOIN unnest($3::text[]) AS terms(term)
            WHERE m.scope_type = $1
              AND m.scope_id = $2
              AND m.is_active
              AND (
                  position(lower(terms.term) in lower(m.content)) > 0
                  OR similarity(m.content, terms.term) >= 0.08
              )
            GROUP BY m.id
            ORDER BY score DESC, m.importance DESC, m.created_at DESC
            LIMIT $4
            """,
            scope.type,
            scope.id,
            terms,
            limit,
        )
        return [
            ScoredMemory(memory=_row_to_memory(row), score=float(row["score"]))
            for row in rows
        ]

    async def list_memories(
        self,
        scope: MemoryScope,
        limit: int = 50,
        include_inactive: bool = False,
        subject_user_id: str | None = None,
    ) -> list[MemoryRecord]:
        if limit <= 0:
            return []
        rows = await self._pool.fetch(
            f"""
            SELECT {_MEMORY_COLUMNS}
            FROM memories
            WHERE scope_type = $1
              AND scope_id = $2
              AND ($3::text IS NULL OR subject_user_id = $3)
              AND ($4 OR is_active)
            ORDER BY importance DESC, created_at DESC
            LIMIT $5
            """,
            scope.type,
            scope.id,
            subject_user_id,
            include_inactive,
            limit,
        )
        return [_row_to_memory(row) for row in rows]

    async def get_memory(
        self, scope: MemoryScope, memory_id: UUID
    ) -> MemoryRecord | None:
        row = await self._pool.fetchrow(
            f"""
            SELECT {_MEMORY_COLUMNS}
            FROM memories
            WHERE id = $1
              AND scope_type = $2
              AND scope_id = $3
              AND is_active
            """,
            memory_id,
            scope.type,
            scope.id,
        )
        return _row_to_memory(row) if row is not None else None

    async def update_memory_embedding(
        self,
        scope: MemoryScope,
        memory_id: UUID,
        embedding: list[float],
        embedding_model: str,
    ) -> bool:
        status = await self._pool.execute(
            """
            UPDATE memories
            SET embedding = $1::vector,
                embedding_model = $2,
                embedding_dim = $3,
                updated_at = now()
            WHERE id = $4
              AND scope_type = $5
              AND scope_id = $6
              AND is_active
            """,
            _vector_literal(embedding),
            embedding_model,
            len(embedding),
            memory_id,
            scope.type,
            scope.id,
        )
        return status.endswith(" 1")

    async def boost_memory(
        self,
        scope: MemoryScope,
        memory_id: UUID,
        *,
        confidence: float,
        importance: float,
        metadata: dict[str, Any] | None = None,
    ) -> bool:
        status = await self._pool.execute(
            """
            UPDATE memories
            SET confidence = GREATEST(confidence, $4),
                importance = GREATEST(importance, $5),
                metadata = metadata || $6::jsonb,
                updated_at = now()
            WHERE id = $1
              AND scope_type = $2
              AND scope_id = $3
              AND is_active
            """,
            memory_id,
            scope.type,
            scope.id,
            confidence,
            importance,
            json.dumps(metadata or {}, ensure_ascii=False, sort_keys=True),
        )
        return status.endswith(" 1")

    async def _refresh_relation(self, conn: asyncpg.Connection, relation_id: UUID) -> None:
        await conn.execute(
            """
            UPDATE graph_relations r
            SET is_active = COALESCE(agg.active, FALSE),
                confidence = COALESCE(agg.max_confidence, r.confidence),
                valid_to = CASE
                    WHEN COALESCE(agg.active, FALSE) THEN NULL
                    ELSE COALESCE(r.valid_to, now())
                END,
                updated_at = now()
            FROM (
                SELECT bool_or(e.is_active AND m.is_active) AS active,
                       max(CASE WHEN e.is_active AND m.is_active THEN e.confidence END) AS max_confidence
                FROM graph_relation_evidence e
                JOIN memories m ON m.id = e.memory_id
                WHERE e.relation_id = $1
            ) agg
            WHERE r.id = $1
            """,
            relation_id,
        )

    async def _on_memories_deactivated(
        self, conn: asyncpg.Connection, scope: MemoryScope, memory_ids: list[UUID]
    ) -> None:
        if not memory_ids:
            return
        rows = await conn.fetch(
            """
            SELECT DISTINCT relation_id
            FROM graph_relation_evidence
            WHERE memory_id = ANY($1::uuid[])
            """,
            memory_ids,
        )
        for row in rows:
            await self._refresh_relation(conn, row["relation_id"])
        await conn.execute(
            """
            INSERT INTO graph_outbox
                (memory_id, scope_type, scope_id, status, attempts, next_retry_at, last_error)
            SELECT unnest($1::uuid[]), $2, $3, 'pending', 0, now(), NULL
            ON CONFLICT (memory_id) DO UPDATE SET
                status = 'pending',
                attempts = 0,
                next_retry_at = now(),
                last_error = NULL,
                updated_at = now()
            """,
            memory_ids,
            scope.type,
            scope.id,
        )

    async def supersede_memory(
        self,
        scope: MemoryScope,
        memory_id: UUID,
        new_memory_id: UUID,
    ) -> bool:
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                row = await conn.fetchrow(
                    """
                    UPDATE memories
                    SET is_active = FALSE,
                        valid_to = now(),
                        superseded_by = $2,
                        updated_at = now()
                    WHERE id = $1
                      AND scope_type = $3
                      AND scope_id = $4
                      AND is_active
                    RETURNING id
                    """,
                    memory_id,
                    new_memory_id,
                    scope.type,
                    scope.id,
                )
                if row is None:
                    return False
                await self._on_memories_deactivated(conn, scope, [row["id"]])
                return True

    async def deactivate_memory(self, scope: MemoryScope, memory_id: UUID) -> bool:
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                row = await conn.fetchrow(
                    """
                    UPDATE memories
                    SET is_active = FALSE,
                        valid_to = now(),
                        updated_at = now()
                    WHERE id = $1
                      AND scope_type = $2
                      AND scope_id = $3
                      AND is_active
                    RETURNING id
                    """,
                    memory_id,
                    scope.type,
                    scope.id,
                )
                if row is None:
                    return False
                await self._on_memories_deactivated(conn, scope, [row["id"]])
                return True

    async def forget_memories(
        self, scope: MemoryScope, subject_user_id: str | None = None
    ) -> int:
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                rows = await conn.fetch(
                    """
                    UPDATE memories
                    SET is_active = FALSE,
                        valid_to = now(),
                        updated_at = now()
                    WHERE scope_type = $1
                      AND scope_id = $2
                      AND is_active
                      AND ($3::text IS NULL OR subject_user_id = $3)
                    RETURNING id
                    """,
                    scope.type,
                    scope.id,
                    subject_user_id,
                )
                memory_ids = [row["id"] for row in rows]
                if memory_ids:
                    await self._on_memories_deactivated(conn, scope, memory_ids)
                return len(memory_ids)

    async def get_summary(self, scope: MemoryScope) -> str | None:
        return await self._pool.fetchval(
            """
            SELECT content
            FROM conversation_summaries
            WHERE scope_type = $1 AND scope_id = $2
            """,
            scope.type,
            scope.id,
        )

    async def get_summary_record(
        self, scope: MemoryScope
    ) -> ConversationSummary | None:
        row = await self._pool.fetchrow(
            """
            SELECT content, token_count, through_message_id
            FROM conversation_summaries
            WHERE scope_type = $1 AND scope_id = $2
            """,
            scope.type,
            scope.id,
        )
        return _row_to_summary(row) if row is not None else None

    async def upsert_summary(
        self,
        scope: MemoryScope,
        content: str,
        token_count: int | None = None,
        through_message_id: int | None = None,
    ) -> None:
        if not content.strip():
            raise ValueError("summary content must not be empty")
        await self._pool.execute(
            """
            INSERT INTO conversation_summaries
                (scope_type, scope_id, content, token_count, through_message_id, updated_at)
            VALUES ($1, $2, $3, $4, $5, now())
            ON CONFLICT (scope_type, scope_id)
            DO UPDATE SET content = EXCLUDED.content,
                          token_count = EXCLUDED.token_count,
                          through_message_id = EXCLUDED.through_message_id,
                          updated_at = now()
            """,
            scope.type,
            scope.id,
            content,
            token_count,
            through_message_id,
        )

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

    async def messages_after(
        self,
        scope: MemoryScope,
        after_message_id: int | None,
        limit: int = 30,
    ) -> list[StoredMessage]:
        if limit <= 0:
            return []
        rows = await self._pool.fetch(
            f"""
            SELECT {_MESSAGE_COLUMNS}
            FROM messages
            WHERE scope_type = $1
              AND scope_id = $2
              AND id > $3
            ORDER BY id ASC
            LIMIT $4
            """,
            scope.type,
            scope.id,
            after_message_id or 0,
            limit,
        )
        return [_row_to_message(row) for row in rows]

    async def get_messages_by_ids(
        self, scope: MemoryScope, message_ids: list[int]
    ) -> list[StoredMessage]:
        if not message_ids:
            return []
        rows = await self._pool.fetch(
            f"""
            SELECT {_MESSAGE_COLUMNS}
            FROM messages
            WHERE scope_type = $1
              AND scope_id = $2
              AND id = ANY($3::bigint[])
            ORDER BY id ASC
            """,
            scope.type,
            scope.id,
            [int(message_id) for message_id in message_ids],
        )
        return [_row_to_message(row) for row in rows]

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
