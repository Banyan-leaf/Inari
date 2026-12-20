"""Transactional PostgreSQL graph truth-source writes."""

from __future__ import annotations

import json
from typing import Any, Sequence, cast
from uuid import UUID, uuid4

import asyncpg

from ports.graph import (
    GraphEntityCandidate,
    GraphMemoryLink,
    GraphRelationCandidate,
)
from ports.memory import MemoryScope
from shared.graph_normalize import normalize_entity_name


def _jsonb(value: dict[str, Any] | None) -> str:
    return json.dumps(value or {}, ensure_ascii=False, sort_keys=True)


def _clamp(value: float) -> float:
    return min(1.0, max(0.0, float(value)))


def _merge_unique(
    first: Sequence[str], second: Sequence[str], limit: int = 30
) -> list[str]:
    result: list[str] = []
    seen: set[str] = set()
    for value in (*first, *second):
        clean = " ".join(str(value).split()).strip()[:80]
        if not clean or clean in seen:
            continue
        seen.add(clean)
        result.append(clean)
        if len(result) >= limit:
            break
    return result


class PostgresGraphWriteRepository:
    """Own graph save, reset and relation-review transactions."""

    def __init__(self, pool: asyncpg.Pool, *, default_max_attempts: int = 5) -> None:
        self._pool = pool
        self._default_max_attempts = max(1, int(default_max_attempts))

    async def _upsert_entity(
        self,
        conn: asyncpg.Connection,
        scope: MemoryScope,
        candidate: GraphEntityCandidate,
        subject_user_id: str | None = None,
    ) -> UUID:
        normalized = normalize_entity_name(candidate.name)
        if not normalized:
            raise ValueError("entity name must not be empty after normalization")
        names = _merge_unique((candidate.name,), candidate.aliases)
        alias_keys = [
            key for key in (normalize_entity_name(name) for name in names) if key
        ]
        alias_keys = list(dict.fromkeys(alias_keys))
        search_keys = alias_keys if candidate.match_aliases else [normalized]
        existing = await conn.fetchrow(
            """
            SELECT id, aliases, alias_keys
            FROM graph_entities
            WHERE scope_type = $1
              AND scope_id = $2
              AND entity_type = $3
              AND is_active
              AND subject_user_id IS NOT DISTINCT FROM $5
              AND (
                  normalized_key = ANY($4::text[])
                  OR alias_keys && $4::text[]
              )
            ORDER BY created_at ASC
            LIMIT 1
            """,
            scope.type,
            scope.id,
            candidate.entity_type,
            search_keys,
            subject_user_id,
        )
        if existing is not None:
            merged_names = _merge_unique(tuple(existing["aliases"] or ()), names)
            merged_keys = _merge_unique(
                tuple(existing["alias_keys"] or ()), alias_keys
            )
            await conn.execute(
                """
                UPDATE graph_entities
                SET aliases = $2,
                    alias_keys = $3,
                    properties = properties || $4::jsonb,
                    confidence = GREATEST(confidence, $5),
                    updated_at = now()
                WHERE id = $1
                """,
                existing["id"],
                merged_names,
                merged_keys,
                _jsonb(candidate.properties),
                _clamp(candidate.confidence),
            )
            return cast(UUID, existing["id"])
        row = await conn.fetchrow(
            """
            INSERT INTO graph_entities
                (id, scope_type, scope_id, entity_type, name, normalized_key,
                 aliases, alias_keys, properties, confidence, subject_user_id)
            VALUES ($1, $2, $3, $4, $5, $6, $7::text[], $8::text[], $9::jsonb, $10, $11)
            ON CONFLICT (scope_type, scope_id, entity_type, normalized_key, subject_user_id)
            DO UPDATE SET
                aliases = EXCLUDED.aliases,
                alias_keys = EXCLUDED.alias_keys,
                properties = graph_entities.properties || EXCLUDED.properties,
                confidence = GREATEST(graph_entities.confidence, EXCLUDED.confidence),
                updated_at = now()
            RETURNING id
            """,
            uuid4(),
            scope.type,
            scope.id,
            candidate.entity_type,
            candidate.name[:80],
            normalized,
            names,
            alias_keys,
            _jsonb(candidate.properties),
            _clamp(candidate.confidence),
            subject_user_id,
        )
        if row is None:
            raise RuntimeError("graph entity upsert returned no row")
        return cast(UUID, row["id"])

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
        unique_memory_ids = list(dict.fromkeys(memory_ids))
        if not unique_memory_ids:
            return
        memory_id_set = set(unique_memory_ids)
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                entity_ids: dict[str, UUID] = {}
                for candidate in entities:
                    entity_ids[candidate.key] = await self._upsert_entity(
                        conn, scope, candidate, subject_user_id
                    )
                for link in links:
                    entity_id = entity_ids.get(link.entity_key)
                    if entity_id is None or link.memory_id not in memory_id_set:
                        continue
                    await conn.execute(
                        """
                        INSERT INTO memory_entities (memory_id, entity_id, confidence)
                        VALUES ($1, $2, $3)
                        ON CONFLICT (memory_id, entity_id)
                        DO UPDATE SET confidence = GREATEST(memory_entities.confidence, EXCLUDED.confidence)
                        """,
                        link.memory_id,
                        entity_id,
                        _clamp(link.confidence),
                    )
                for relation in relations:
                    source_id = entity_ids.get(relation.source_key)
                    target_id = entity_ids.get(relation.target_key)
                    if (
                        source_id is None
                        or target_id is None
                        or relation.memory_id not in memory_id_set
                    ):
                        continue
                    relation_row = await conn.fetchrow(
                        """
                        INSERT INTO graph_relations
                            (id, scope_type, scope_id, source_entity_id, target_entity_id,
                             relation_type, confidence, source_memory_id, is_active,
                             review_status, valid_to, subject_user_id)
                        VALUES ($1, $2, $3, $4, $5, $6, $7, $8, TRUE, $9, NULL, $10)
                        ON CONFLICT (scope_type, scope_id, source_entity_id,
                                     target_entity_id, relation_type)
                        DO UPDATE SET
                            confidence = GREATEST(graph_relations.confidence, EXCLUDED.confidence),
                            source_memory_id = EXCLUDED.source_memory_id,
                            subject_user_id = EXCLUDED.subject_user_id,
                            review_status = CASE
                                WHEN EXCLUDED.review_status = 'active' THEN 'active'
                                WHEN graph_relations.review_status = 'active' THEN 'active'
                                ELSE graph_relations.review_status
                            END,
                            updated_at = now()
                        RETURNING id
                        """,
                        uuid4(),
                        scope.type,
                        scope.id,
                        source_id,
                        target_id,
                        relation.relation_type,
                        _clamp(relation.confidence),
                        relation.memory_id,
                        "active" if relation.is_active else "pending",
                        subject_user_id,
                    )
                    if relation_row is None:
                        raise RuntimeError("graph relation upsert returned no row")
                    relation_id = cast(UUID, relation_row["id"])
                    await conn.execute(
                        """
                        INSERT INTO graph_relation_evidence
                            (relation_id, memory_id, confidence, is_active)
                        VALUES ($1, $2, $3, $4)
                        ON CONFLICT (relation_id, memory_id) DO UPDATE SET
                            confidence = GREATEST(
                                graph_relation_evidence.confidence,
                                EXCLUDED.confidence
                            ),
                            is_active = EXCLUDED.is_active,
                            updated_at = now()
                        """,
                        relation_id,
                        relation.memory_id,
                        _clamp(relation.confidence),
                        bool(relation.is_active),
                    )
                    await self._refresh_relation(conn, relation_id)
                for memory_id in unique_memory_ids:
                    await conn.execute(
                        """
                        INSERT INTO graph_outbox
                            (memory_id, scope_type, scope_id, status, attempts,
                             max_attempts, next_retry_at, last_error)
                        VALUES ($1, $2, $3, 'pending', 0, $4, now(), NULL)
                        ON CONFLICT (memory_id) DO UPDATE SET
                            status = 'pending',
                            attempts = 0,
                            max_attempts = EXCLUDED.max_attempts,
                            next_retry_at = now(),
                            last_error = NULL,
                            updated_at = now()
                        """,
                        memory_id,
                        scope.type,
                        scope.id,
                        self._default_max_attempts,
                    )

    async def reset_memory_graph(
        self,
        scope: MemoryScope,
        memory_id: UUID,
        *,
        max_attempts: int | None = None,
    ) -> bool:
        attempts = max(1, int(max_attempts or self._default_max_attempts))
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                exists = await conn.fetchval(
                    """
                    SELECT 1 FROM memories
                    WHERE id = $1 AND scope_type = $2 AND scope_id = $3 AND is_active
                    """,
                    memory_id,
                    scope.type,
                    scope.id,
                )
                if not exists:
                    return False
                await conn.execute(
                    "DELETE FROM graph_relation_evidence WHERE memory_id = $1",
                    memory_id,
                )
                await conn.execute(
                    "DELETE FROM memory_entities WHERE memory_id = $1", memory_id
                )
                await conn.execute(
                    "DELETE FROM graph_outbox WHERE memory_id = $1", memory_id
                )
                await conn.execute(
                    "DELETE FROM graph_extract_jobs WHERE memory_id = $1", memory_id
                )
                await conn.execute(
                    """
                    UPDATE graph_relations r
                    SET is_active = COALESCE(ev.is_active, false),
                        updated_at = now()
                    FROM (
                        SELECT r2.id, bool_or(e.is_active) AS is_active
                        FROM graph_relations r2
                        LEFT JOIN graph_relation_evidence e ON e.relation_id = r2.id
                        WHERE r2.scope_type = $1 AND r2.scope_id = $2
                        GROUP BY r2.id
                    ) ev
                    WHERE r.id = ev.id
                      AND r.is_active IS DISTINCT FROM COALESCE(ev.is_active, false)
                    """,
                    scope.type,
                    scope.id,
                )
                await conn.execute(
                    """
                    INSERT INTO graph_extract_jobs
                        (memory_id, scope_type, scope_id, user_id, request_id,
                         status, attempts, max_attempts, next_retry_at, last_error)
                    SELECT id, scope_type, scope_id, COALESCE(subject_user_id, $4),
                           $5, 'pending', 0, $6, now(), NULL
                    FROM memories
                    WHERE id = $1 AND scope_type = $2 AND scope_id = $3 AND is_active
                    ON CONFLICT (memory_id) DO UPDATE SET
                        status = 'pending',
                        attempts = 0,
                        max_attempts = EXCLUDED.max_attempts,
                        next_retry_at = now(),
                        last_error = NULL,
                        request_id = EXCLUDED.request_id,
                        updated_at = now()
                    """,
                    memory_id,
                    scope.type,
                    scope.id,
                    scope.id,
                    "memory-rebuild",
                    attempts,
                )
                return True

    async def review_relation(
        self, relation_id: UUID, *, approve: bool, reviewer: str
    ) -> bool:
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                relation = await conn.fetchrow(
                    """
                    SELECT id, scope_type, scope_id, source_memory_id
                    FROM graph_relations
                    WHERE id = $1 AND review_status = 'pending'
                    FOR UPDATE
                    """,
                    relation_id,
                )
                if relation is None:
                    return False
                evidence_rows = await conn.fetch(
                    "SELECT memory_id FROM graph_relation_evidence WHERE relation_id = $1",
                    relation_id,
                )
                memory_ids = {
                    cast(UUID, row["memory_id"])
                    for row in evidence_rows
                    if row["memory_id"] is not None
                }
                if relation["source_memory_id"] is not None:
                    memory_ids.add(cast(UUID, relation["source_memory_id"]))
                await conn.execute(
                    """
                    UPDATE graph_relation_evidence
                    SET is_active = $2, updated_at = now()
                    WHERE relation_id = $1
                    """,
                    relation_id,
                    bool(approve),
                )
                await conn.execute(
                    """
                    UPDATE graph_relations
                    SET review_status = $2,
                        reviewed_by = $3,
                        reviewed_at = now(),
                        is_active = $4,
                        valid_to = CASE WHEN $4 THEN NULL ELSE now() END,
                        updated_at = now()
                    WHERE id = $1
                    """,
                    relation_id,
                    "approved" if approve else "rejected",
                    reviewer,
                    bool(approve),
                )
                for memory_id in memory_ids:
                    await conn.execute(
                        """
                        INSERT INTO graph_outbox
                            (memory_id, scope_type, scope_id, status, attempts,
                             max_attempts, next_retry_at, last_error)
                        VALUES ($1, $2, $3, 'pending', 0, $4, now(), NULL)
                        ON CONFLICT (memory_id) DO UPDATE SET
                            status = 'pending',
                            attempts = 0,
                            max_attempts = EXCLUDED.max_attempts,
                            next_retry_at = now(),
                            last_error = NULL,
                            updated_at = now()
                        """,
                        memory_id,
                        relation["scope_type"],
                        relation["scope_id"],
                        self._default_max_attempts,
                    )
        return True
