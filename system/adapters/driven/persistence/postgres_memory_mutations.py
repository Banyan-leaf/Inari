"""Transactional and direct PostgreSQL memory mutations."""

from __future__ import annotations

import json
import math
from typing import Any, cast
from uuid import UUID, uuid4

import asyncpg

from ports.memory import MemoryRecord, MemoryScope, ScopeType

_MEMORY_COLUMNS = """
id, scope_type, scope_id, subject_user_id, kind, content, importance, confidence,
source_message_ids, valid_from, valid_to, is_active, metadata,
embedding_model, embedding_dim, created_at, updated_at, reasoning_content, superseded_by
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
        return cast(dict[str, Any], value)
    if isinstance(value, str) and value:
        loaded: object = json.loads(value)
        if isinstance(loaded, dict):
            return cast(dict[str, Any], loaded)
    return {}


def _row_to_memory(row: asyncpg.Record) -> MemoryRecord:
    return MemoryRecord(
        id=cast(UUID, row["id"]),
        scope=MemoryScope(
            type=cast(ScopeType, str(row["scope_type"])),
            id=str(row["scope_id"]),
        ),
        subject_user_id=row["subject_user_id"],
        kind=str(row["kind"]),
        content=str(row["content"]),
        importance=float(row["importance"]),
        confidence=float(row["confidence"]),
        source_message_ids=tuple(int(value) for value in (row["source_message_ids"] or ())),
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


class PostgresMemoryMutationRepository:
    """Own memory writes and deactivation side effects."""

    def __init__(self, pool: asyncpg.Pool) -> None:
        self._pool = pool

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
        if embedding:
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
            [int(value) for value in (source_message_ids or [])],
            _jsonb(metadata),
            reasoning_content,
        )
        if row is None:
            raise RuntimeError("memory insert returned no row")
        return _row_to_memory(row)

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
            WHERE id = $4 AND scope_type = $5 AND scope_id = $6 AND is_active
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
            WHERE id = $1 AND scope_type = $2 AND scope_id = $3 AND is_active
            """,
            memory_id,
            scope.type,
            scope.id,
            confidence,
            importance,
            _jsonb(metadata),
        )
        return status.endswith(" 1")

    async def _refresh_relation(
        self, conn: asyncpg.Connection, relation_id: UUID
    ) -> None:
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
        self,
        conn: asyncpg.Connection,
        scope: MemoryScope,
        memory_ids: list[UUID],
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
            await self._refresh_relation(conn, cast(UUID, row["relation_id"]))
        await conn.execute(
            """
            INSERT INTO graph_outbox
                (memory_id, scope_type, scope_id, status, attempts, next_retry_at, last_error)
            SELECT unnest($1::uuid[]), $2, $3, 'pending', 0, now(), NULL
            ON CONFLICT (memory_id) DO UPDATE SET
                status = 'pending', attempts = 0, next_retry_at = now(),
                last_error = NULL, updated_at = now()
            """,
            memory_ids,
            scope.type,
            scope.id,
        )

    async def supersede_memory(
        self, scope: MemoryScope, memory_id: UUID, new_memory_id: UUID
    ) -> bool:
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                row = await conn.fetchrow(
                    """
                    UPDATE memories
                    SET is_active = FALSE, valid_to = now(), superseded_by = $2,
                        updated_at = now()
                    WHERE id = $1 AND scope_type = $3 AND scope_id = $4 AND is_active
                    RETURNING id
                    """,
                    memory_id,
                    new_memory_id,
                    scope.type,
                    scope.id,
                )
                if row is None:
                    return False
                await self._on_memories_deactivated(
                    conn, scope, [cast(UUID, row["id"])]
                )
                return True

    async def update_memory_content(
        self,
        scope: MemoryScope,
        memory_id: UUID,
        content: str,
        *,
        embedding: list[float] | None = None,
        embedding_model: str | None = None,
        metadata_patch: dict[str, Any] | None = None,
    ) -> MemoryRecord | None:
        embedding_literal = _vector_literal(embedding) if embedding is not None else None
        embedding_dim = len(embedding) if embedding is not None else None
        row = await self._pool.fetchrow(
            f"""
            UPDATE memories
            SET content = $3, embedding = $4::vector, embedding_model = $5,
                embedding_dim = $6, metadata = metadata || $7::jsonb,
                updated_at = now()
            WHERE id = $1 AND scope_type = $2 AND scope_id = $8
            RETURNING {_MEMORY_COLUMNS}
            """,
            memory_id,
            scope.type,
            content,
            embedding_literal,
            embedding_model,
            embedding_dim,
            _jsonb(metadata_patch),
            scope.id,
        )
        return _row_to_memory(row) if row is not None else None

    async def deactivate_memory(self, scope: MemoryScope, memory_id: UUID) -> bool:
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                row = await conn.fetchrow(
                    """
                    UPDATE memories
                    SET is_active = FALSE, valid_to = now(), updated_at = now()
                    WHERE id = $1 AND scope_type = $2 AND scope_id = $3 AND is_active
                    RETURNING id
                    """,
                    memory_id,
                    scope.type,
                    scope.id,
                )
                if row is None:
                    return False
                await self._on_memories_deactivated(
                    conn, scope, [cast(UUID, row["id"])]
                )
                return True

    async def forget_memories(
        self, scope: MemoryScope, subject_user_id: str | None = None
    ) -> int:
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                rows = await conn.fetch(
                    """
                    UPDATE memories
                    SET is_active = FALSE, valid_to = now(), updated_at = now()
                    WHERE scope_type = $1 AND scope_id = $2 AND is_active
                      AND ($3::text IS NULL OR subject_user_id = $3)
                    RETURNING id
                    """,
                    scope.type,
                    scope.id,
                    subject_user_id,
                )
                memory_ids = [cast(UUID, row["id"]) for row in rows]
                if memory_ids:
                    await self._on_memories_deactivated(conn, scope, memory_ids)
                return len(memory_ids)
