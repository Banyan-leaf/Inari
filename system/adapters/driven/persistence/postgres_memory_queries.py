#!/usr/bin/env python3
"""PostgreSQL memory read repository (asyncpg + pgvector + pg_trgm)."""

from __future__ import annotations

import json
import math
from typing import Any, cast
from uuid import UUID

import asyncpg

from ports.memory import (
    MemoryEmbeddingCandidate,
    MemoryRecord,
    MemoryScope,
    ScoredMemory,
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


def _loads_json(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return cast(dict[str, Any], value)
    if isinstance(value, str) and value:
        loaded = json.loads(value)
        if isinstance(loaded, dict):
            return cast(dict[str, Any], loaded)
    return {}


def _scope_from_row(row: asyncpg.Record) -> MemoryScope:
    return MemoryScope(type=row["scope_type"], id=row["scope_id"])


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


class PostgresMemoryQueryRepository:
    """Scope-safe memory retrieval and maintenance projections."""

    def __init__(self, pool: asyncpg.Pool) -> None:
        self._pool = pool

    async def find_exact_memory(
        self,
        scope: MemoryScope,
        content: str,
        *,
        subject_user_id: str | None = None,
        include_shared: bool = True,
    ) -> MemoryRecord | None:
        args: list[Any] = [scope.type, scope.id, content]
        subject_filter = ""
        if subject_user_id is not None:
            args.append(subject_user_id)
            placeholder = f"${len(args)}"
            if include_shared:
                subject_filter = (
                    f" AND (subject_user_id = {placeholder} OR subject_user_id IS NULL)"
                )
            else:
                subject_filter = f" AND subject_user_id = {placeholder}"
        row = await self._pool.fetchrow(
            f"""
            SELECT {_MEMORY_COLUMNS}
            FROM memories
            WHERE scope_type = $1
              AND scope_id = $2
              AND is_active
              AND content = $3
              {subject_filter}
            ORDER BY created_at DESC
            LIMIT 1
            """,
            *args,
        )
        if row is None:
            row = await self._pool.fetchrow(
                f"""
                SELECT {_MEMORY_COLUMNS}
                FROM memories
                WHERE scope_type = $1
                  AND scope_id = $2
                  AND is_active
                  AND regexp_replace(lower(content), '[[:space:][:punct:]]', '', 'g')
                      = regexp_replace(lower($3), '[[:space:][:punct:]]', '', 'g')
                  {subject_filter}
                ORDER BY created_at DESC
                LIMIT 1
                """,
                *args,
            )
        return _row_to_memory(row) if row is not None else None

    async def vector_search(
        self,
        scope: MemoryScope,
        embedding: list[float],
        limit: int = 20,
        embedding_model: str | None = None,
        subject_user_id: str | None = None,
        include_shared: bool = True,
    ) -> list[ScoredMemory]:
        if limit <= 0:
            return []
        vector = _vector_literal(embedding)
        vector_dim = len(embedding)
        distance = f"(embedding::vector({vector_dim}) <=> $3::vector({vector_dim}))"
        args: list[Any] = [scope.type, scope.id, vector, vector_dim]
        subject_filter = ""
        if subject_user_id is not None:
            args.append(subject_user_id)
            placeholder = f"${len(args)}"
            if include_shared:
                subject_filter = (
                    f" AND (subject_user_id = {placeholder} OR subject_user_id IS NULL)"
                )
            else:
                subject_filter = f" AND subject_user_id = {placeholder}"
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
              {subject_filter}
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
        subject_user_id: str | None = None,
        include_shared: bool = True,
    ) -> list[ScoredMemory]:
        if limit <= 0:
            return []
        terms = [term.strip() for term in keywords if term and term.strip()]
        if not terms:
            return []

        args: list[Any] = [scope.type, scope.id, terms]
        subject_filter = ""
        if subject_user_id is not None:
            args.append(subject_user_id)
            placeholder = f"${len(args)}"
            if include_shared:
                subject_filter = (
                    f" AND (m.subject_user_id = {placeholder} OR m.subject_user_id IS NULL)"
                )
            else:
                subject_filter = f" AND m.subject_user_id = {placeholder}"
        limit_placeholder = f"${len(args) + 1}"
        args.append(limit)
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
              {subject_filter}
              AND (
                  position(lower(terms.term) in lower(m.content)) > 0
                  OR similarity(m.content, terms.term) >= 0.08
              )
            GROUP BY m.id
            ORDER BY score DESC, m.importance DESC, m.created_at DESC
            LIMIT {limit_placeholder}
            """,
            *args,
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

    async def list_embedding_reindex_candidates(
        self,
        *,
        scope: MemoryScope | None,
        embedding_model: str | None,
        embedding_dimension: int | None,
        force: bool,
        limit: int,
    ) -> list[MemoryEmbeddingCandidate]:
        conditions = ["is_active"]
        params: list[object] = []
        if scope is not None:
            params.extend([scope.type, scope.id])
            conditions.append(f"scope_type = ${len(params) - 1}")
            conditions.append(f"scope_id = ${len(params)}")
        if not force:
            if embedding_model is None or embedding_dimension is None:
                raise ValueError("embedding model and dimension are required")
            params.extend([embedding_model, embedding_dimension])
            conditions.append(
                f"(embedding IS NULL OR embedding_model IS DISTINCT FROM ${len(params) - 1} "
                f"OR embedding_dim IS DISTINCT FROM ${len(params)})"
            )
        params.append(max(1, min(500, int(limit))))
        rows = await self._pool.fetch(
            "SELECT id, scope_type, scope_id, content FROM memories "
            f"WHERE {' AND '.join(conditions)} ORDER BY id LIMIT ${len(params)}",
            *params,
        )
        return [
            MemoryEmbeddingCandidate(
                id=row["id"],
                scope=MemoryScope(type=row["scope_type"], id=row["scope_id"]),
                content=str(row["content"]),
            )
            for row in rows
        ]
