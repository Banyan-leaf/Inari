"""PostgreSQL admin tool settings, snapshots and audit persistence."""

from __future__ import annotations

from datetime import date, datetime
import json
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


def _loads_json(value: Any) -> Any:
    if isinstance(value, dict):
        return cast(dict[str, Any], value)
    if isinstance(value, list):
        return cast(list[Any], value)
    if isinstance(value, str) and value:
        loaded: object = json.loads(value)
        if isinstance(loaded, dict):
            return cast(dict[str, Any], loaded)
        if isinstance(loaded, list):
            return cast(list[Any], loaded)
    return {}


class PostgresAdminConfigRepository:
    """Own tool policy/toggle configuration, snapshots and audit writes."""

    def __init__(self, pool: asyncpg.Pool) -> None:
        self._pool = pool

    async def list_tool_policies(self) -> list[dict[str, Any]]:
        rows = await self._pool.fetch(
            """
            SELECT scope_type, scope_id, tool_name, decision,
                   require_approval, rate_limit_per_minute, updated_by, updated_at
            FROM tool_policies
            ORDER BY scope_type, scope_id, tool_name
            """
        )
        return [_row(row) for row in rows]

    async def upsert_tool_policy(
        self,
        *,
        scope_type: str,
        scope_id: str,
        tool_name: str,
        decision: str,
        require_approval: bool | None,
        rate_limit_per_minute: int | None,
        actor: str,
    ) -> None:
        await self._pool.execute(
            """
            INSERT INTO tool_policies
                (scope_type, scope_id, tool_name, decision, require_approval,
                 rate_limit_per_minute, updated_by, updated_at)
            VALUES ($1, $2, $3, $4, $5, $6, $7, now())
            ON CONFLICT (scope_type, scope_id, tool_name) DO UPDATE SET
                decision = EXCLUDED.decision,
                require_approval = EXCLUDED.require_approval,
                rate_limit_per_minute = EXCLUDED.rate_limit_per_minute,
                updated_by = EXCLUDED.updated_by,
                updated_at = now()
            """,
            scope_type,
            scope_id,
            tool_name,
            decision,
            require_approval,
            rate_limit_per_minute,
            actor,
        )

    async def delete_tool_policy(
        self, scope_type: str, scope_id: str, tool_name: str
    ) -> bool:
        status = await self._pool.execute(
            """
            DELETE FROM tool_policies
            WHERE scope_type = $1 AND scope_id = $2 AND tool_name = $3
            """,
            scope_type,
            scope_id,
            tool_name,
        )
        return status.endswith(" 1")

    async def get_config_snapshot(
        self, snapshot_id: int
    ) -> dict[str, Any] | None:
        row = await self._pool.fetchrow(
            """
            SELECT id, version_hash, payload, created_by, created_at
            FROM config_snapshots WHERE id = $1
            """,
            snapshot_id,
        )
        if row is None:
            return None
        return {**_row(row), "payload": _loads_json(row["payload"])}

    async def replace_tool_toggles(
        self, toggles: dict[str, bool], actor: str
    ) -> None:
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                await conn.execute("DELETE FROM tool_settings")
                for tool_name, enabled in toggles.items():
                    await conn.execute(
                        """
                        INSERT INTO tool_settings (tool_name, enabled, updated_by, updated_at)
                        VALUES ($1, $2, $3, now())
                        """,
                        str(tool_name),
                        bool(enabled),
                        actor,
                    )

    async def replace_tool_policies(
        self, policies: list[dict[str, Any]], actor: str
    ) -> None:
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                await conn.execute("DELETE FROM tool_policies")
                for policy in policies:
                    await conn.execute(
                        """
                        INSERT INTO tool_policies
                            (scope_type, scope_id, tool_name, decision,
                             require_approval, rate_limit_per_minute, updated_by, updated_at)
                        VALUES ($1, $2, $3, $4, $5, $6, $7, now())
                        """,
                        str(policy["scope_type"]),
                        str(policy["scope_id"]),
                        str(policy["tool_name"]),
                        str(policy["decision"]),
                        policy.get("require_approval"),
                        policy.get("rate_limit_per_minute"),
                        actor,
                    )

    async def insert_config_snapshot(
        self, *, version_hash: str, payload: dict[str, Any], actor: str
    ) -> dict[str, Any]:
        row = await self._pool.fetchrow(
            """
            INSERT INTO config_snapshots (version_hash, payload, created_by)
            VALUES ($1, $2::jsonb, $3)
            RETURNING id, version_hash, payload, created_by, created_at
            """,
            version_hash,
            json.dumps(_json_safe(payload), ensure_ascii=False, sort_keys=True),
            actor,
        )
        if row is None:
            raise RuntimeError("config snapshot insert returned no row")
        return {**_row(row), "payload": _loads_json(row["payload"])}

    async def list_config_snapshots(
        self, limit: int = 20
    ) -> list[dict[str, Any]]:
        safe_limit = max(1, min(100, limit))
        rows = await self._pool.fetch(
            """
            SELECT id, version_hash, payload, created_by, created_at
            FROM config_snapshots ORDER BY id DESC LIMIT $1
            """,
            safe_limit,
        )
        return [
            {**_row(row), "payload": _loads_json(row["payload"])} for row in rows
        ]

    async def record_admin_audit(
        self,
        *,
        actor: str,
        action: str,
        target: str | None,
        status: str,
        detail: dict[str, Any] | None = None,
    ) -> None:
        await self._pool.execute(
            """
            INSERT INTO admin_audit_logs (actor, action, target, status, detail)
            VALUES ($1, $2, $3, $4, $5::jsonb)
            """,
            actor,
            action,
            target,
            status,
            json.dumps(_json_safe(detail or {}), ensure_ascii=False, sort_keys=True),
        )

    async def load_tool_toggles(self) -> dict[str, bool]:
        rows = await self._pool.fetch(
            "SELECT tool_name, enabled FROM tool_settings"
        )
        return {str(row["tool_name"]): bool(row["enabled"]) for row in rows}

    async def set_tool_toggle(
        self, tool_name: str, enabled: bool, actor: str
    ) -> None:
        await self._pool.execute(
            """
            INSERT INTO tool_settings (tool_name, enabled, updated_by, updated_at)
            VALUES ($1, $2, $3, now())
            ON CONFLICT (tool_name) DO UPDATE SET
                enabled = EXCLUDED.enabled,
                updated_by = EXCLUDED.updated_by,
                updated_at = now()
            """,
            tool_name,
            bool(enabled),
            actor,
        )
