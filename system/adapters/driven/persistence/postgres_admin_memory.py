"""Read-only PostgreSQL admin memory listing."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, cast
from uuid import UUID

import asyncpg


def _json_safe(value: Any) -> Any:
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, dict):
        mapping = cast(dict[object, object], value)
        return {str(key): _json_safe(item) for key, item in mapping.items()}
    if isinstance(value, list):
        return [_json_safe(item) for item in cast(list[object], value)]
    if isinstance(value, tuple):
        return [_json_safe(item) for item in cast(tuple[object, ...], value)]
    return value


def _row(row: asyncpg.Record) -> dict[str, Any]:
    return {key: _json_safe(value) for key, value in dict(row).items()}


class PostgresAdminMemoryRepository:
    """Own the admin memory-list read model."""

    def __init__(self, pool: asyncpg.Pool) -> None:
        self._pool = pool

    async def list_memories(
        self,
        *,
        scope_type: str | None = None,
        scope_id: str | None = None,
        subject_user_id: str | None = None,
        include_inactive: bool = False,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        conditions: list[str] = ["TRUE"]
        params: list[Any] = []
        if scope_type is not None and scope_id is not None:
            params.append(scope_type)
            conditions.append(f"scope_type = ${len(params)}")
            params.append(scope_id)
            conditions.append(f"scope_id = ${len(params)}")
        if subject_user_id is not None:
            params.append(subject_user_id)
            conditions.append(f"subject_user_id = ${len(params)}")
        if not include_inactive:
            conditions.append("is_active")
        params.append(max(1, min(500, limit)))
        rows = await self._pool.fetch(
            f"""
            SELECT id, scope_type, scope_id, subject_user_id, kind, content,
                   importance, confidence, is_active, created_at, updated_at,
                   superseded_by
            FROM memories
            WHERE {' AND '.join(conditions)}
            ORDER BY created_at DESC
            LIMIT ${len(params)}
            """,
            *params,
        )
        return [_row(row) for row in rows]
