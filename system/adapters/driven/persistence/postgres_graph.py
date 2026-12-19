#!/usr/bin/env python3
# Inari · PostgreSQL 图记忆真相源：实体/关系/证据与 outbox
# 文件：system/adapters/driven/persistence/postgres_graph.py
# 版本：随 Inari 仓库统一管理
# 依赖：asyncpg, json, ports.graph, ports.memory, shared.graph_normalize, typing, uuid
# 联动：被 composition.runtime, scripts.backfill_graph, scripts.rebuild_graph_projection, tests.integration.test_graph_flow 导入
# 层级：Adapter — Driven / persistence
"""PostgreSQL 图记忆真相源：实体/关系/证据与 outbox。"""

from __future__ import annotations

import json
from typing import Any, Sequence
from uuid import UUID, uuid4

import asyncpg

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
from shared.graph_normalize import normalize_entity_name


# ============================================================================
# 1. 主要实现
# ============================================================================
def _jsonb(value: dict[str, Any] | None) -> str:
    """_jsonb：PostgreSQL 图记忆真相源：实体/关系/证据与 outbox的内部辅助操作。

    Args:
        value: 参数。（dict[str, Any] | None）

    Returns:
        str。
    """
    return json.dumps(value or {}, ensure_ascii=False, sort_keys=True)


def _loads_json(value: Any) -> dict[str, Any]:
    """_loads_json：PostgreSQL 图记忆真相源：实体/关系/证据与 outbox的内部辅助操作。

    Args:
        value: 参数。（Any）

    Returns:
        dict[str, Any]。
    """
    if isinstance(value, dict):
        return value
    if isinstance(value, str) and value:
        loaded = json.loads(value)
        if isinstance(loaded, dict):
            return loaded
    return {}


def _scope_from_row(row: asyncpg.Record) -> MemoryScope:
    """_scope_from_row：PostgreSQL 图记忆真相源：实体/关系/证据与 outbox的内部辅助操作。

    Args:
        row: 参数。（asyncpg.Record）

    Returns:
        MemoryScope。
    """
    return MemoryScope(type=row["scope_type"], id=row["scope_id"])


def _row_to_entity(row: asyncpg.Record) -> GraphEntity:
    """_row_to_entity：PostgreSQL 图记忆真相源：实体/关系/证据与 outbox的内部辅助操作。

    Args:
        row: 参数。（asyncpg.Record）

    Returns:
        GraphEntity。
    """
    return GraphEntity(
        id=row["id"],
        scope=_scope_from_row(row),
        entity_type=str(row["entity_type"]),
        name=str(row["name"]),
        normalized_key=str(row["normalized_key"]),
        aliases=tuple(str(v) for v in (row["aliases"] or ())),
        properties=_loads_json(row["properties"]),
        confidence=float(row["confidence"]),
        is_active=bool(row["is_active"]),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        subject_user_id=row["subject_user_id"],
    )


def _row_to_relation(row: asyncpg.Record) -> GraphRelation:
    """_row_to_relation：PostgreSQL 图记忆真相源：实体/关系/证据与 outbox的内部辅助操作。

    Args:
        row: 参数。（asyncpg.Record）

    Returns:
        GraphRelation。
    """
    return GraphRelation(
        id=row["id"],
        scope=_scope_from_row(row),
        source_entity_id=row["source_entity_id"],
        target_entity_id=row["target_entity_id"],
        relation_type=str(row["relation_type"]),
        confidence=float(row["confidence"]),
        source_memory_id=row["source_memory_id"],
        is_active=bool(row["is_active"]),
        valid_from=row["valid_from"],
        valid_to=row["valid_to"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        review_status=str(row["review_status"] or "active"),
        subject_user_id=row["subject_user_id"],
    )


def _clamp(value: float) -> float:
    """_clamp：PostgreSQL 图记忆真相源：实体/关系/证据与 outbox的内部辅助操作。

    Args:
        value: 参数。（float）

    Returns:
        float。
    """
    return min(1.0, max(0.0, float(value)))


def _updated_count(status: str) -> int:
    """_updated_count：PostgreSQL 图记忆真相源：实体/关系/证据与 outbox的内部辅助操作。

    Args:
        status: 参数。（str）

    Returns:
        int。
    """
    try:
        return int(status.rsplit(" ", 1)[-1])
    except (ValueError, IndexError):
        return 0


def _merge_unique(first: Sequence[str], second: Sequence[str], limit: int = 30) -> list[str]:
    """_merge_unique：PostgreSQL 图记忆真相源：实体/关系/证据与 outbox的内部辅助操作。

    Args:
        first: 参数。（Sequence[str]）
        second: 参数。（Sequence[str]）
        limit: 参数。（int）

    Returns:
        list[str]。
    """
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


class PostgresGraphRepository:
    """PostgresGraphRepository：PostgreSQL 图记忆真相源：实体/关系/证据与 outbox。"""
    def __init__(self, pool: asyncpg.Pool, *, default_max_attempts: int = 5) -> None:
        """初始化实例。"""
        self._pool = pool
        self._default_max_attempts = max(1, int(default_max_attempts))

    async def _upsert_entity(
        self,
        conn: asyncpg.Connection,
        scope: MemoryScope,
        candidate: GraphEntityCandidate,
        subject_user_id: str | None = None,
    ) -> UUID:
        """_upsert_entity：PostgreSQL 图记忆真相源：实体/关系/证据与 outbox的内部辅助操作。

        Args:
            conn: 参数。（asyncpg.Connection）
            scope: 记忆作用域。（MemoryScope）
            candidate: 参数。（GraphEntityCandidate）
            subject_user_id: 参数。（str | None）

        Returns:
            UUID。
        """
        normalized = normalize_entity_name(candidate.name)
        if not normalized:
            raise ValueError("entity name must not be empty after normalization")
        names = _merge_unique((candidate.name,), candidate.aliases)
        alias_keys = [
            key
            for key in (normalize_entity_name(name) for name in names)
            if key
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
            return existing["id"]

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
        return row["id"]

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
        """save_graph：实现PostgreSQL 图记忆真相源：实体/关系/证据与 outbox对应逻辑。

        Args:
            scope: 记忆作用域。（MemoryScope）
            entities: 参数。（Sequence[GraphEntityCandidate]）
            relations: 参数。（Sequence[GraphRelationCandidate]）
            links: 参数。（Sequence[GraphMemoryLink]）
            memory_ids: 参数。（Sequence[UUID]）
            subject_user_id: 参数。（str | None）

        Returns:
            None。
        """
        memory_ids = list(dict.fromkeys(memory_ids))
        if not memory_ids:
            return
        memory_id_set = set(memory_ids)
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
                    relation_id = relation_row["id"]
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
                        scope.type,
                        scope.id,
                        self._default_max_attempts,
                    )

    async def reset_memory_graph(
        self, scope: MemoryScope, memory_id: UUID, *, max_attempts: int | None = None
    ) -> bool:
        """清除一条记忆的旧图关联并重新排入抽取任务（用于记忆内容修正后重建图）。"""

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
                    "DELETE FROM memory_entities WHERE memory_id = $1",
                    memory_id,
                )
                await conn.execute(
                    "DELETE FROM graph_outbox WHERE memory_id = $1",
                    memory_id,
                )
                await conn.execute(
                    "DELETE FROM graph_extract_jobs WHERE memory_id = $1",
                    memory_id,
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

    async def memory_ids_without_outbox(
        self, scope: MemoryScope, memory_ids: Sequence[UUID]
    ) -> list[UUID]:
        """memory_ids_without_outbox：实现PostgreSQL 图记忆真相源：实体/关系/证据与 outbox对应逻辑。

        Args:
            scope: 记忆作用域。（MemoryScope）
            memory_ids: 参数。（Sequence[UUID]）

        Returns:
            list[UUID]。
        """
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
        return [row["id"] for row in rows]

    async def _refresh_relation(
        self, conn: asyncpg.Connection, relation_id: UUID
    ) -> None:
        """_refresh_relation：PostgreSQL 图记忆真相源：实体/关系/证据与 outbox的内部辅助操作。

        Args:
            conn: 参数。（asyncpg.Connection）
            relation_id: 参数。（UUID）

        Returns:
            None。
        """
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

    async def enqueue_graph_extraction(
        self,
        *,
        scope: MemoryScope,
        user_id: str,
        memory_ids: Sequence[UUID],
        request_id: str | None = None,
        max_attempts: int = 5,
    ) -> int:
        """enqueue_graph_extraction：实现PostgreSQL 图记忆真相源：实体/关系/证据与 outbox对应逻辑。

        Args:
            scope: 记忆作用域。（MemoryScope）
            user_id: QQ 用户 ID。（str）
            memory_ids: 参数。（Sequence[UUID]）
            request_id: 参数。（str | None）
            max_attempts: 参数。（int）

        Returns:
            int。
        """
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
        """claim_graph_extract_job：实现PostgreSQL 图记忆真相源：实体/关系/证据与 outbox对应逻辑。

        Returns:
            GraphExtractJob | None。
        """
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
                    memory_id=row["memory_id"],
                    scope=_scope_from_row(row),
                    user_id=str(row["user_id"]),
                    request_id=row["request_id"],
                    attempts=int(row["attempts"]),
                    max_attempts=int(row["max_attempts"]),
                )

    async def mark_graph_extract_job_done(self, job_id: int) -> bool:
        """mark_graph_extract_job_done：实现PostgreSQL 图记忆真相源：实体/关系/证据与 outbox对应逻辑。

        Args:
            job_id: 参数。（int）

        Returns:
            bool。
        """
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
        """fail_graph_extract_job：实现PostgreSQL 图记忆真相源：实体/关系/证据与 outbox对应逻辑。

        Args:
            job_id: 参数。（int）
            error_type: 参数。（str）
            retry_delay_seconds: 参数。（int）

        Returns:
            str | None。
        """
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
        """requeue_graph_extract_processing：实现PostgreSQL 图记忆真相源：实体/关系/证据与 outbox对应逻辑。

        Returns:
            int。
        """
        status = await self._pool.execute(
            """
            UPDATE graph_extract_jobs
            SET status = 'pending', updated_at = now()
            WHERE status = 'processing'
            """
        )
        return _updated_count(status)

    async def requeue_failed_graph_outbox(self) -> int:
        """requeue_failed_graph_outbox：实现PostgreSQL 图记忆真相源：实体/关系/证据与 outbox对应逻辑。

        Returns:
            int。
        """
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

    async def list_entities(
        self, scope: MemoryScope, limit: int = 100
    ) -> list[GraphEntity]:
        """list_entities：实现PostgreSQL 图记忆真相源：实体/关系/证据与 outbox对应逻辑。

        Args:
            scope: 记忆作用域。（MemoryScope）
            limit: 参数。（int）

        Returns:
            list[GraphEntity]。
        """
        if limit <= 0:
            return []
        rows = await self._pool.fetch(
            """
            SELECT * FROM graph_entities
            WHERE scope_type = $1 AND scope_id = $2 AND is_active
            ORDER BY entity_type ASC, name ASC
            LIMIT $3
            """,
            scope.type,
            scope.id,
            limit,
        )
        return [_row_to_entity(row) for row in rows]

    async def list_relations(
        self,
        scope: MemoryScope,
        limit: int = 100,
        include_inactive: bool = False,
    ) -> list[GraphRelation]:
        """list_relations：实现PostgreSQL 图记忆真相源：实体/关系/证据与 outbox对应逻辑。

        Args:
            scope: 记忆作用域。（MemoryScope）
            limit: 参数。（int）
            include_inactive: 参数。（bool）

        Returns:
            list[GraphRelation]。
        """
        if limit <= 0:
            return []
        rows = await self._pool.fetch(
            """
            SELECT * FROM graph_relations
            WHERE scope_type = $1 AND scope_id = $2
              AND ($3 OR is_active)
            ORDER BY created_at ASC
            LIMIT $4
            """,
            scope.type,
            scope.id,
            include_inactive,
            limit,
        )
        return [_row_to_relation(row) for row in rows]

    async def list_pending_relations(self, limit: int = 50) -> list[dict]:
        """list_pending_relations：实现PostgreSQL 图记忆真相源：实体/关系/证据与 outbox对应逻辑。

        Args:
            limit: 参数。（int）

        Returns:
            list[dict]。
        """
        limit = max(1, min(200, limit))
        rows = await self._pool.fetch(
            """
            SELECT r.id, r.scope_type, r.scope_id, r.relation_type, r.confidence,
                   r.source_memory_id, r.created_at,
                   se.name AS source_name, se.entity_type AS source_type,
                   te.name AS target_name, te.entity_type AS target_type,
                   m.content AS memory_content
            FROM graph_relations r
            JOIN graph_entities se ON se.id = r.source_entity_id
            JOIN graph_entities te ON te.id = r.target_entity_id
            LEFT JOIN memories m ON m.id = r.source_memory_id
            WHERE r.review_status = 'pending' AND NOT r.is_active
            ORDER BY r.created_at DESC
            LIMIT $1
            """,
            limit,
        )
        return [
            {
                "id": str(row["id"]),
                "scope": f"{row['scope_type']}:{row['scope_id']}",
                "source_name": row["source_name"],
                "source_type": row["source_type"],
                "relation_type": row["relation_type"],
                "target_name": row["target_name"],
                "target_type": row["target_type"],
                "confidence": float(row["confidence"]),
                "source_memory_id": str(row["source_memory_id"])
                if row["source_memory_id"]
                else None,
                "memory_content": row["memory_content"],
                "created_at": row["created_at"].isoformat()
                if row["created_at"] is not None
                else None,
            }
            for row in rows
        ]

    async def review_relation(
        self, relation_id: UUID, *, approve: bool, reviewer: str
    ) -> bool:
        """review_relation：实现PostgreSQL 图记忆真相源：实体/关系/证据与 outbox对应逻辑。

        Args:
            relation_id: 参数。（UUID）
            approve: 参数。（bool）
            reviewer: 参数。（str）

        Returns:
            bool。
        """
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
                    row["memory_id"] for row in evidence_rows if row["memory_id"] is not None
                }
                if relation["source_memory_id"] is not None:
                    memory_ids.add(relation["source_memory_id"])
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

    async def claim_graph_outbox(self) -> GraphOutboxJob | None:
        """claim_graph_outbox：实现PostgreSQL 图记忆真相源：实体/关系/证据与 outbox对应逻辑。

        Returns:
            GraphOutboxJob | None。
        """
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
                    memory_id=row["memory_id"],
                    scope=_scope_from_row(row),
                    attempts=int(row["attempts"]),
                    max_attempts=int(row["max_attempts"]),
                )

    async def get_memory_graph_data(
        self, scope: MemoryScope, memory_id: UUID
    ) -> MemoryGraphData:
        """get_memory_graph_data：实现PostgreSQL 图记忆真相源：实体/关系/证据与 outbox对应逻辑。

        Args:
            scope: 记忆作用域。（MemoryScope）
            memory_id: 参数。（UUID）

        Returns:
            MemoryGraphData。
        """
        active = await self._pool.fetchval(
            """
            SELECT is_active FROM memories
            WHERE id = $1 AND scope_type = $2 AND scope_id = $3
            """,
            memory_id,
            scope.type,
            scope.id,
        )
        if active is None:
            return MemoryGraphData(memory_id=memory_id, memory_active=False)

        entity_rows = await self._pool.fetch(
            """
            SELECT DISTINCT e.*
            FROM graph_entities e
            WHERE e.scope_type = $2
              AND e.scope_id = $3
              AND e.is_active
              AND (
                  e.id IN (
                      SELECT entity_id FROM memory_entities WHERE memory_id = $1
                  )
                  OR e.id IN (
                      SELECT r.source_entity_id
                      FROM graph_relations r
                      JOIN graph_relation_evidence ev ON ev.relation_id = r.id
                      WHERE ev.memory_id = $1
                        AND r.is_active
                        AND r.scope_type = $2
                        AND r.scope_id = $3
                      UNION
                      SELECT r.target_entity_id
                      FROM graph_relations r
                      JOIN graph_relation_evidence ev ON ev.relation_id = r.id
                      WHERE ev.memory_id = $1
                        AND r.is_active
                        AND r.scope_type = $2
                        AND r.scope_id = $3
                  )
              )
            ORDER BY e.created_at ASC
            """,
            memory_id,
            scope.type,
            scope.id,
        )
        relation_rows = await self._pool.fetch(
            """
            SELECT DISTINCT r.*
            FROM graph_relations r
            JOIN graph_relation_evidence ev ON ev.relation_id = r.id
            WHERE ev.memory_id = $1
              AND r.scope_type = $2
              AND r.scope_id = $3
            ORDER BY r.created_at ASC
            """,
            memory_id,
            scope.type,
            scope.id,
        )
        about_rows = await self._pool.fetch(
            """
            SELECT me.entity_id
            FROM memory_entities me
            JOIN graph_entities ge ON ge.id = me.entity_id
            WHERE me.memory_id = $1
              AND ge.is_active
              AND ge.scope_type = $2
              AND ge.scope_id = $3
            ORDER BY me.entity_id
            """,
            memory_id,
            scope.type,
            scope.id,
        )
        return MemoryGraphData(
            memory_id=memory_id,
            memory_active=bool(active),
            entities=tuple(_row_to_entity(row) for row in entity_rows),
            relations=tuple(_row_to_relation(row) for row in relation_rows),
            about_entity_ids=tuple(row["entity_id"] for row in about_rows),
        )

    async def mark_graph_outbox_done(self, job_id: int) -> bool:
        """mark_graph_outbox_done：实现PostgreSQL 图记忆真相源：实体/关系/证据与 outbox对应逻辑。

        Args:
            job_id: 参数。（int）

        Returns:
            bool。
        """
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
        """fail_graph_outbox：实现PostgreSQL 图记忆真相源：实体/关系/证据与 outbox对应逻辑。

        Args:
            job_id: 参数。（int）
            error_type: 参数。（str）
            retry_delay_seconds: 参数。（int）

        Returns:
            str | None。
        """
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
        """requeue_graph_outbox_processing：实现PostgreSQL 图记忆真相源：实体/关系/证据与 outbox对应逻辑。

        Returns:
            int。
        """
        status = await self._pool.execute(
            """
            UPDATE graph_outbox
            SET status = 'pending', updated_at = now()
            WHERE status = 'processing'
            """
        )
        try:
            return int(status.rsplit(" ", 1)[-1])
        except (ValueError, IndexError):
            return 0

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
        """search_seed_entities：实现PostgreSQL 图记忆真相源：实体/关系/证据与 outbox对应逻辑。

        Args:
            scope: 记忆作用域。（MemoryScope）
            user_id: QQ 用户 ID。（str）
            terms: 参数。（Sequence[str]）
            limit: 参数。（int）
            subject_user_id: 参数。（str | None）
            include_shared: 参数。（bool）

        Returns:
            list[UUID]。
        """
        if limit <= 0:
            return []
        result: list[UUID] = []
        seen: set[UUID] = set()
        # user entity seed
        user_args: list[Any] = [scope.type, scope.id, str(user_id)]
        if subject_user_id is not None:
            user_args.append(subject_user_id)
            placeholder = f"${len(user_args)}"
            if include_shared:
                user_filter = f" AND (subject_user_id = {placeholder} OR subject_user_id IS NULL)"
            else:
                user_filter = f" AND subject_user_id = {placeholder}"
        else:
            user_filter = ""
        user_entity = await self._pool.fetchval(
            f"""
            SELECT id FROM graph_entities
            WHERE scope_type = $1
              AND scope_id = $2
              AND entity_type = 'Person'
              AND is_active
              AND properties->>'user_id' = $3
              {user_filter}
            LIMIT 1
            """,
            *user_args,
        )
        if user_entity is not None:
            result.append(user_entity)
            seen.add(user_entity)

        normalized_terms = list(
            dict.fromkeys(
                key
                for key in (normalize_entity_name(term) for term in terms)
                if len(key) >= 2
            )
        )
        if normalized_terms and len(result) < limit:
            term_args: list[Any] = [scope.type, scope.id, normalized_terms]
            if subject_user_id is not None:
                term_args.append(subject_user_id)
                placeholder = f"${len(term_args)}"
                if include_shared:
                    term_filter = f" AND (e.subject_user_id = {placeholder} OR e.subject_user_id IS NULL)"
                else:
                    term_filter = f" AND e.subject_user_id = {placeholder}"
            else:
                term_filter = ""
            limit_placeholder = f"${len(term_args) + 1}"
            term_args.append(limit)
            rows = await self._pool.fetch(
                f"""
                SELECT e.id
                FROM graph_entities e
                CROSS JOIN unnest($3::text[]) AS term(value)
                WHERE e.scope_type = $1
                  AND e.scope_id = $2
                  AND e.is_active
                  {term_filter}
                  AND (
                      position(term.value in e.normalized_key) > 0
                      OR EXISTS (
                          SELECT 1 FROM unnest(e.alias_keys) AS alias_key
                          WHERE position(term.value in alias_key) > 0
                      )
                  )
                GROUP BY e.id
                ORDER BY max(e.confidence) DESC, max(e.updated_at) DESC
                LIMIT {limit_placeholder}
                """,
                *term_args,
            )
            for row in rows:
                entity_id = row["id"]
                if entity_id in seen:
                    continue
                result.append(entity_id)
                seen.add(entity_id)
                if len(result) >= limit:
                    break
        return result
