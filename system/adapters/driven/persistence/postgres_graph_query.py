"""Read-only PostgreSQL graph queries."""

from __future__ import annotations

import json
from typing import Any, Sequence, cast
from uuid import UUID

import asyncpg

from ports.graph import GraphEntity, GraphRelation, MemoryGraphData
from ports.memory import MemoryScope, ScopeType
from shared.graph_normalize import normalize_entity_name


def _loads_json(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return cast(dict[str, Any], value)
    if isinstance(value, str) and value:
        loaded = json.loads(value)
        if isinstance(loaded, dict):
            return cast(dict[str, Any], loaded)
    return {}


def _scope_from_row(row: asyncpg.Record) -> MemoryScope:
    return MemoryScope(
        type=cast(ScopeType, str(row["scope_type"])),
        id=str(row["scope_id"]),
    )


def _row_to_entity(row: asyncpg.Record) -> GraphEntity:
    return GraphEntity(
        id=row["id"],
        scope=_scope_from_row(row),
        entity_type=str(row["entity_type"]),
        name=str(row["name"]),
        normalized_key=str(row["normalized_key"]),
        aliases=tuple(str(value) for value in (row["aliases"] or ())),
        properties=_loads_json(row["properties"]),
        confidence=float(row["confidence"]),
        is_active=bool(row["is_active"]),
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        subject_user_id=row["subject_user_id"],
    )


def _row_to_relation(row: asyncpg.Record) -> GraphRelation:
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


class PostgresGraphQueryRepository:
    """Own graph reads that do not participate in write transactions."""

    def __init__(self, pool: asyncpg.Pool) -> None:
        self._pool = pool

    async def list_entities(
        self, scope: MemoryScope, limit: int = 100
    ) -> list[GraphEntity]:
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

    async def list_pending_relations(
        self, limit: int = 50
    ) -> list[dict[str, Any]]:
        safe_limit = max(1, min(200, limit))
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
            safe_limit,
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

    async def get_memory_graph_data(
        self, scope: MemoryScope, memory_id: UUID
    ) -> MemoryGraphData:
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
        if limit <= 0:
            return []
        result: list[UUID] = []
        seen: set[UUID] = set()
        user_args: list[Any] = [scope.type, scope.id, str(user_id)]
        if subject_user_id is not None:
            user_args.append(subject_user_id)
            placeholder = f"${len(user_args)}"
            user_filter = (
                f" AND (subject_user_id = {placeholder} OR subject_user_id IS NULL)"
                if include_shared
                else f" AND subject_user_id = {placeholder}"
            )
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
            entity_id = cast(UUID, user_entity)
            result.append(entity_id)
            seen.add(entity_id)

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
                term_filter = (
                    f" AND (e.subject_user_id = {placeholder} OR e.subject_user_id IS NULL)"
                    if include_shared
                    else f" AND e.subject_user_id = {placeholder}"
                )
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
                entity_id = cast(UUID, row["id"])
                if entity_id in seen:
                    continue
                result.append(entity_id)
                seen.add(entity_id)
                if len(result) >= limit:
                    break
        return result
