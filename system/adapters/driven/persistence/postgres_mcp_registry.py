"""PostgreSQL MCP registry, status and discovered-tool persistence."""

from __future__ import annotations

from datetime import date, datetime
import json
import os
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


def _loads_json(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return cast(dict[str, Any], value)
    if isinstance(value, str) and value:
        loaded: object = json.loads(value)
        if isinstance(loaded, dict):
            return cast(dict[str, Any], loaded)
    return {}


def _mcp_config_key() -> str:
    key = os.getenv("MCP_SECRET_KEY", "").strip()
    if not key:
        raise RuntimeError("MCP_SECRET_KEY is required for MCP config storage")
    return key


class PostgresMcpRegistryRepository:
    """Own encrypted MCP config and discovery cache lifecycle."""

    def __init__(self, pool: asyncpg.Pool) -> None:
        self._pool = pool

    async def _encrypt_config(self, config: dict[str, Any]) -> dict[str, str]:
        raw = json.dumps(_json_safe(config), ensure_ascii=False, sort_keys=True)
        encrypted = await self._pool.fetchval(
            "SELECT encode(pgp_sym_encrypt($1, $2), 'base64')",
            raw,
            _mcp_config_key(),
        )
        return {"enc": str(encrypted)}

    async def _decrypt_config(self, config: Any) -> dict[str, Any]:
        loaded = _loads_json(config)
        if set(loaded) != {"enc"}:
            return loaded
        raw = await self._pool.fetchval(
            "SELECT pgp_sym_decrypt(decode($1, 'base64'), $2)",
            str(loaded["enc"]),
            _mcp_config_key(),
        )
        decoded: object = json.loads(str(raw))
        return cast(dict[str, Any], decoded) if isinstance(decoded, dict) else {}

    async def list_mcp_server_rows(self) -> list[dict[str, Any]]:
        rows = await self._pool.fetch(
            """
            SELECT name, config, enabled, updated_by, updated_at
            FROM mcp_servers ORDER BY name
            """
        )
        return [
            {
                "name": str(row["name"]),
                "config": await self._decrypt_config(row["config"]),
                "enabled": bool(row["enabled"]),
                "updated_by": row["updated_by"],
                "updated_at": _json_safe(row["updated_at"]),
            }
            for row in rows
        ]

    async def upsert_mcp_server(
        self,
        *,
        name: str,
        config: dict[str, Any],
        enabled: bool,
        actor: str,
    ) -> None:
        encrypted = await self._encrypt_config(config)
        await self._pool.execute(
            """
            INSERT INTO mcp_servers (name, config, enabled, updated_by, updated_at)
            VALUES ($1, $2::jsonb, $3, $4, now())
            ON CONFLICT (name) DO UPDATE SET
                config = EXCLUDED.config,
                enabled = EXCLUDED.enabled,
                updated_by = EXCLUDED.updated_by,
                updated_at = now()
            """,
            name,
            json.dumps(encrypted, ensure_ascii=False),
            bool(enabled),
            actor,
        )

    async def replace_mcp_servers(
        self, servers: list[dict[str, Any]], actor: str
    ) -> None:
        encrypted_servers = [
            (
                str(server["name"]),
                await self._encrypt_config(dict(server.get("config") or {})),
                bool(server.get("enabled", True)),
            )
            for server in servers
        ]
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                await conn.execute("DELETE FROM mcp_servers")
                for name, encrypted, enabled in encrypted_servers:
                    await conn.execute(
                        """
                        INSERT INTO mcp_servers
                            (name, config, enabled, updated_by, updated_at)
                        VALUES ($1, $2::jsonb, $3, $4, now())
                        """,
                        name,
                        json.dumps(encrypted, ensure_ascii=False),
                        enabled,
                        actor,
                    )

    async def delete_mcp_server(self, name: str) -> bool:
        status = await self._pool.execute(
            "DELETE FROM mcp_servers WHERE name = $1", name
        )
        return status.endswith(" 1")

    async def set_mcp_server_enabled(
        self, name: str, enabled: bool, actor: str
    ) -> bool:
        status = await self._pool.execute(
            """
            UPDATE mcp_servers
            SET enabled = $2, updated_by = $3, updated_at = now()
            WHERE name = $1
            """,
            name,
            bool(enabled),
            actor,
        )
        return status.endswith(" 1")

    async def record_mcp_server_status(
        self,
        *,
        name: str,
        status: str,
        error: str | None,
        tool_count: int,
    ) -> None:
        await self._pool.execute(
            """
            INSERT INTO mcp_server_status
                (name, last_status, last_error, tool_count, last_checked_at)
            VALUES ($1, $2, $3, $4, now())
            ON CONFLICT (name) DO UPDATE SET
                last_status = EXCLUDED.last_status,
                last_error = EXCLUDED.last_error,
                tool_count = EXCLUDED.tool_count,
                last_checked_at = now()
            """,
            name,
            status,
            error,
            max(0, int(tool_count)),
        )

    async def list_mcp_server_statuses(self) -> dict[str, dict[str, Any]]:
        rows = await self._pool.fetch(
            """
            SELECT name, last_status, last_error, tool_count, last_checked_at
            FROM mcp_server_status
            """
        )
        return {
            str(row["name"]): {
                "last_status": row["last_status"],
                "last_error": row["last_error"],
                "tool_count": int(row["tool_count"]),
                "last_checked_at": _json_safe(row["last_checked_at"]),
            }
            for row in rows
        }

    async def replace_mcp_tools(
        self, server_name: str, tools: list[dict[str, Any]]
    ) -> None:
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                await conn.execute(
                    "DELETE FROM mcp_tools WHERE server_name = $1", server_name
                )
                for tool in tools:
                    await conn.execute(
                        """
                        INSERT INTO mcp_tools
                            (server_name, original_name, exposed_name, description,
                             schema, schema_hash, enabled, admin_only, last_seen)
                        VALUES ($1, $2, $3, $4, $5::jsonb, $6, $7, $8, now())
                        """,
                        server_name,
                        tool["original_name"],
                        tool["exposed_name"],
                        tool.get("description", ""),
                        json.dumps(
                            tool.get("schema") or {},
                            ensure_ascii=False,
                            sort_keys=True,
                        ),
                        tool["schema_hash"],
                        bool(tool.get("enabled", True)),
                        bool(tool.get("admin_only", False)),
                    )

    async def list_mcp_tools(
        self, server_name: str | None = None
    ) -> list[dict[str, Any]]:
        if server_name:
            rows = await self._pool.fetch(
                """
                SELECT server_name, original_name, exposed_name, description,
                       schema, schema_hash, enabled, admin_only, last_seen
                FROM mcp_tools WHERE server_name = $1 ORDER BY exposed_name
                """,
                server_name,
            )
        else:
            rows = await self._pool.fetch(
                """
                SELECT server_name, original_name, exposed_name, description,
                       schema, schema_hash, enabled, admin_only, last_seen
                FROM mcp_tools ORDER BY server_name, exposed_name
                """
            )
        return [
            {**_row(row), "schema": _loads_json(row["schema"])} for row in rows
        ]
