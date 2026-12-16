#!/usr/bin/env python3
# Inari · M4 管理台只读查询、审计与工具开关持久化
# 文件：system/adapters/driven/persistence/postgres_admin.py
# 版本：随 Inari 仓库统一管理
# 依赖：asyncpg, datetime, json, os, typing, uuid
# 联动：被 composition.runtime, tests.integration.test_admin_repo 导入
# 层级：Adapter — Driven / persistence
"""M4 管理台只读查询、审计与工具开关持久化。"""

from __future__ import annotations

from datetime import date, datetime
import json
import os
from typing import Any
from uuid import UUID

import asyncpg


# ============================================================================
# 1. 主要实现
# ============================================================================
def _json_safe(value: Any) -> Any:
    """_json_safe：M4 管理台只读查询、审计与工具开关持久化的内部辅助操作。

    Args:
        value: 参数。（Any）

    Returns:
        Any。
    """
    if isinstance(value, (datetime, date)):
        return value.isoformat()
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, dict):
        return {str(key): _json_safe(item) for key, item in value.items()}
    if isinstance(value, (list, tuple)):
        return [_json_safe(item) for item in value]
    return value


def _row(row: asyncpg.Record) -> dict[str, Any]:
    """_row：M4 管理台只读查询、审计与工具开关持久化的内部辅助操作。

    Args:
        row: 参数。（asyncpg.Record）

    Returns:
        dict[str, Any]。
    """
    return {
        key: _json_safe(value)
        for key, value in dict(row).items()
    }


def _loads_json(value: Any) -> Any:
    """_loads_json：M4 管理台只读查询、审计与工具开关持久化的内部辅助操作。

    Args:
        value: 参数。（Any）

    Returns:
        Any。
    """
    if isinstance(value, (dict, list)):
        return value
    if isinstance(value, str) and value:
        try:
            return json.loads(value)
        except ValueError:
            return {}
    return {}


def _mcp_config_key() -> str:
    """_mcp_config_key：M4 管理台只读查询、审计与工具开关持久化的内部辅助操作。

    Returns:
        str。
    """
    key = os.getenv("MCP_SECRET_KEY", "").strip()
    if not key:
        raise RuntimeError("MCP_SECRET_KEY is required for MCP config storage")
    return key


class PostgresAdminRepository:
    """PostgresAdminRepository：M4 管理台只读查询、审计与工具开关持久化。"""
    def __init__(self, pool: asyncpg.Pool) -> None:
        """初始化实例。"""
        self._pool = pool

    async def overview(self) -> dict[str, Any]:
        """overview：实现M4 管理台只读查询、审计与工具开关持久化对应逻辑。

        Returns:
            dict[str, Any]。
        """
        row = await self._pool.fetchrow(
            """
            SELECT
                (SELECT count(*) FROM messages) AS messages,
                (SELECT count(*) FROM memories WHERE is_active) AS active_memories,
                (SELECT count(*) FROM memories) AS total_memories,
                (SELECT count(*) FROM conversation_summaries) AS summaries,
                (SELECT count(*) FROM retrieval_logs) AS retrieval_logs,
                (SELECT count(*) FROM llm_usage_logs) AS llm_usage_logs,
                (SELECT count(*) FROM graph_entities) AS graph_entities,
                (SELECT count(*) FROM graph_relations WHERE is_active) AS active_graph_relations,
                (SELECT count(*) FROM graph_relation_evidence) AS graph_evidence,
                (SELECT count(*) FROM tool_approvals WHERE status = 'pending' AND expires_at > now()) AS pending_approvals,
                (SELECT count(*) FROM tool_audit_logs) AS tool_audit_logs,
                (SELECT count(*) FROM admin_audit_logs) AS admin_audit_logs
            """
        )
        queue_rows = await self._pool.fetch(
            """
            SELECT 'turn_jobs' AS queue, status, count(*) AS count
            FROM turn_jobs GROUP BY status
            UNION ALL
            SELECT 'graph_extract_jobs', status, count(*) FROM graph_extract_jobs GROUP BY status
            UNION ALL
            SELECT 'graph_outbox', status, count(*) FROM graph_outbox GROUP BY status
            UNION ALL
            SELECT 'tool_approvals', status, count(*) FROM tool_approvals GROUP BY status
            """
        )
        queues: dict[str, dict[str, int]] = {}
        for queue_row in queue_rows:
            queues.setdefault(str(queue_row["queue"]), {})[
                str(queue_row["status"])
            ] = int(queue_row["count"])
        return {"tables": _row(row), "queues": queues}

    async def list_memories(
        self,
        *,
        scope_type: str | None = None,
        scope_id: str | None = None,
        subject_user_id: str | None = None,
        include_inactive: bool = False,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        """list_memories：实现M4 管理台只读查询、审计与工具开关持久化对应逻辑。

        Args:
            scope_type: 参数。（str | None）
            scope_id: 参数。（str | None）
            subject_user_id: 参数。（str | None）
            include_inactive: 参数。（bool）
            limit: 参数。（int）

        Returns:
            list[dict[str, Any]]。
        """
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

    async def list_jobs(self, limit: int = 50) -> dict[str, Any]:
        """list_jobs：实现M4 管理台只读查询、审计与工具开关持久化对应逻辑。

        Args:
            limit: 参数。（int）

        Returns:
            dict[str, Any]。
        """
        limit = max(1, min(200, limit))
        turn_jobs = await self._pool.fetch(
            """
            SELECT id, request_id, scope_type, scope_id, user_id, status,
                   attempts, max_attempts, next_retry_at, last_error,
                   created_at, updated_at
            FROM turn_jobs ORDER BY id DESC LIMIT $1
            """,
            limit,
        )
        extract_jobs = await self._pool.fetch(
            """
            SELECT id, memory_id, scope_type, scope_id, user_id, request_id,
                   status, attempts, max_attempts, next_retry_at, last_error,
                   created_at, updated_at
            FROM graph_extract_jobs ORDER BY id DESC LIMIT $1
            """,
            limit,
        )
        outbox = await self._pool.fetch(
            """
            SELECT id, memory_id, scope_type, scope_id, status, attempts,
                   max_attempts, next_retry_at, last_error, created_at, updated_at
            FROM graph_outbox ORDER BY id DESC LIMIT $1
            """,
            limit,
        )
        return {
            "turn_jobs": [_row(row) for row in turn_jobs],
            "graph_extract_jobs": [_row(row) for row in extract_jobs],
            "graph_outbox": [_row(row) for row in outbox],
        }

    async def list_approvals(
        self, status: str | None = None, limit: int = 100
    ) -> list[dict[str, Any]]:
        """list_approvals：实现M4 管理台只读查询、审计与工具开关持久化对应逻辑。

        Args:
            status: 参数。（str | None）
            limit: 参数。（int）

        Returns:
            list[dict[str, Any]]。
        """
        limit = max(1, min(200, limit))
        if status:
            rows = await self._pool.fetch(
                """
                SELECT id, request_id, scope_type, scope_id, user_id, tool_name,
                       arguments_hash, arguments_preview,
                       left(coalesce(request_text, ''), 1000) AS request_text,
                       request_is_admin, status, decided_by_user_id, decided_at,
                       expires_at, created_at
                FROM tool_approvals
                WHERE status = $1
                ORDER BY created_at DESC
                LIMIT $2
                """,
                status,
                limit,
            )
        else:
            rows = await self._pool.fetch(
                """
                SELECT id, request_id, scope_type, scope_id, user_id, tool_name,
                       arguments_hash, arguments_preview,
                       left(coalesce(request_text, ''), 1000) AS request_text,
                       request_is_admin, status, decided_by_user_id, decided_at,
                       expires_at, created_at
                FROM tool_approvals
                ORDER BY created_at DESC
                LIMIT $1
                """,
                limit,
            )
        return [_row(row) for row in rows]

    async def recent_tool_audit(self, limit: int = 100) -> list[dict[str, Any]]:
        """recent_tool_audit：实现M4 管理台只读查询、审计与工具开关持久化对应逻辑。

        Args:
            limit: 参数。（int）

        Returns:
            list[dict[str, Any]]。
        """
        limit = max(1, min(300, limit))
        rows = await self._pool.fetch(
            """
            SELECT id, request_id, scope_type, scope_id, user_id, tool_name,
                   arguments_hash, arguments_preview, status, approval_id,
                   error_type, latency_ms, result_summary, created_at
            FROM tool_audit_logs ORDER BY id DESC LIMIT $1
            """,
            limit,
        )
        return [_row(row) for row in rows]

    async def usage_summary(self, days: int = 7) -> dict[str, Any]:
        """usage_summary：实现M4 管理台只读查询、审计与工具开关持久化对应逻辑。

        Args:
            days: 参数。（int）

        Returns:
            dict[str, Any]。
        """
        days = max(1, min(90, days))
        rows = await self._pool.fetch(
            """
            SELECT date_trunc('day', created_at)::date AS day, stage,
                   count(*) AS calls,
                   sum(prompt_tokens)::bigint AS prompt_tokens,
                   sum(completion_tokens)::bigint AS completion_tokens,
                   sum(reasoning_tokens)::bigint AS reasoning_tokens,
                   sum(total_tokens)::bigint AS total_tokens,
                   round(avg(latency_ms))::bigint AS avg_latency_ms,
                   sum(CASE WHEN NOT success THEN 1 ELSE 0 END)::bigint AS failures
            FROM llm_usage_logs
            WHERE created_at >= now() - ($1 * interval '1 day')
            GROUP BY 1, 2
            ORDER BY 1 DESC, 2
            """,
            days,
        )
        return {"days": days, "rows": [_row(row) for row in rows]}

    async def recent_admin_audit(self, limit: int = 100) -> list[dict[str, Any]]:
        """recent_admin_audit：实现M4 管理台只读查询、审计与工具开关持久化对应逻辑。

        Args:
            limit: 参数。（int）

        Returns:
            list[dict[str, Any]]。
        """
        limit = max(1, min(200, limit))
        rows = await self._pool.fetch(
            """
            SELECT id, actor, action, target, status, detail, created_at
            FROM admin_audit_logs ORDER BY id DESC LIMIT $1
            """,
            limit,
        )
        return [
            {**_row(row), "detail": _loads_json(row["detail"])} for row in rows
        ]

    async def _encrypt_mcp_config(self, config: dict[str, Any]) -> dict[str, str]:
        """_encrypt_mcp_config：M4 管理台只读查询、审计与工具开关持久化的内部辅助操作。

        Args:
            config: 参数。（dict[str, Any]）

        Returns:
            dict[str, str]。
        """
        key = _mcp_config_key()
        raw = json.dumps(_json_safe(config), ensure_ascii=False, sort_keys=True)
        encrypted = await self._pool.fetchval(
            "SELECT encode(pgp_sym_encrypt($1, $2), 'base64')", raw, key
        )
        return {"enc": str(encrypted)}

    async def _decrypt_mcp_config(self, config: Any) -> dict[str, Any]:
        """_decrypt_mcp_config：M4 管理台只读查询、审计与工具开关持久化的内部辅助操作。

        Args:
            config: 参数。（Any）

        Returns:
            dict[str, Any]。
        """
        loaded = _loads_json(config)
        if not (isinstance(loaded, dict) and set(loaded.keys()) == {"enc"}):
            return loaded
        key = _mcp_config_key()
        raw = await self._pool.fetchval(
            "SELECT pgp_sym_decrypt(decode($1, 'base64'), $2)",
            str(loaded["enc"]),
            key,
        )
        decoded = json.loads(str(raw))
        return decoded if isinstance(decoded, dict) else {}

    async def list_mcp_server_rows(self) -> list[dict[str, Any]]:
        """list_mcp_server_rows：实现M4 管理台只读查询、审计与工具开关持久化对应逻辑。

        Returns:
            list[dict[str, Any]]。
        """
        rows = await self._pool.fetch(
            """
            SELECT name, config, enabled, updated_by, updated_at
            FROM mcp_servers ORDER BY name
            """
        )
        result: list[dict[str, Any]] = []
        for row in rows:
            result.append(
                {
                    "name": str(row["name"]),
                    "config": await self._decrypt_mcp_config(row["config"]),
                    "enabled": bool(row["enabled"]),
                    "updated_by": row["updated_by"],
                    "updated_at": _json_safe(row["updated_at"]),
                }
            )
        return result

    async def upsert_mcp_server(
        self,
        *,
        name: str,
        config: dict[str, Any],
        enabled: bool,
        actor: str,
    ) -> None:
        """upsert_mcp_server：实现M4 管理台只读查询、审计与工具开关持久化对应逻辑。

        Args:
            name: 名称。（str）
            config: 参数。（dict[str, Any]）
            enabled: 参数。（bool）
            actor: 参数。（str）

        Returns:
            None。
        """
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
            json.dumps(await self._encrypt_mcp_config(config), ensure_ascii=False),
            bool(enabled),
            actor,
        )

    async def replace_mcp_servers(
        self, servers: list[dict[str, Any]], actor: str
    ) -> None:
        """replace_mcp_servers：实现M4 管理台只读查询、审计与工具开关持久化对应逻辑。

        Args:
            servers: 参数。（list[dict[str, Any]]）
            actor: 参数。（str）

        Returns:
            None。
        """
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                await conn.execute("DELETE FROM mcp_servers")
                for server in servers:
                    encrypted_config = await self._encrypt_mcp_config(
                        dict(server.get("config") or {})
                    )
                    await conn.execute(
                        """
                        INSERT INTO mcp_servers
                            (name, config, enabled, updated_by, updated_at)
                        VALUES ($1, $2::jsonb, $3, $4, now())
                        """,
                        str(server["name"]),
                        json.dumps(encrypted_config, ensure_ascii=False),
                        bool(server.get("enabled", True)),
                        actor,
                    )

    async def delete_mcp_server(self, name: str) -> bool:
        """delete_mcp_server：实现M4 管理台只读查询、审计与工具开关持久化对应逻辑。

        Args:
            name: 名称。（str）

        Returns:
            bool。
        """
        status = await self._pool.execute(
            "DELETE FROM mcp_servers WHERE name = $1", name
        )
        return status.endswith(" 1")

    async def set_mcp_server_enabled(
        self, name: str, enabled: bool, actor: str
    ) -> bool:
        """set_mcp_server_enabled：实现M4 管理台只读查询、审计与工具开关持久化对应逻辑。

        Args:
            name: 名称。（str）
            enabled: 参数。（bool）
            actor: 参数。（str）

        Returns:
            bool。
        """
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
        """record_mcp_server_status：实现M4 管理台只读查询、审计与工具开关持久化对应逻辑。

        Args:
            name: 名称。（str）
            status: 参数。（str）
            error: 参数。（str | None）
            tool_count: 参数。（int）

        Returns:
            None。
        """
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
        """list_mcp_server_statuses：实现M4 管理台只读查询、审计与工具开关持久化对应逻辑。

        Returns:
            dict[str, dict[str, Any]]。
        """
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
        """replace_mcp_tools：实现M4 管理台只读查询、审计与工具开关持久化对应逻辑。

        Args:
            server_name: 参数。（str）
            tools: 工具列表。（list[dict[str, Any]]）

        Returns:
            None。
        """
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
        """list_mcp_tools：实现M4 管理台只读查询、审计与工具开关持久化对应逻辑。

        Args:
            server_name: 参数。（str | None）

        Returns:
            list[dict[str, Any]]。
        """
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

    async def list_tool_policies(self) -> list[dict[str, Any]]:
        """list_tool_policies：实现M4 管理台只读查询、审计与工具开关持久化对应逻辑。

        Returns:
            list[dict[str, Any]]。
        """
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
        """upsert_tool_policy：实现M4 管理台只读查询、审计与工具开关持久化对应逻辑。

        Args:
            scope_type: 参数。（str）
            scope_id: 参数。（str）
            tool_name: 工具名称。（str）
            decision: 参数。（str）
            require_approval: 参数。（bool | None）
            rate_limit_per_minute: 参数。（int | None）
            actor: 参数。（str）

        Returns:
            None。
        """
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
        """delete_tool_policy：实现M4 管理台只读查询、审计与工具开关持久化对应逻辑。

        Args:
            scope_type: 参数。（str）
            scope_id: 参数。（str）
            tool_name: 工具名称。（str）

        Returns:
            bool。
        """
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

    async def get_config_snapshot(self, snapshot_id: int) -> dict[str, Any] | None:
        """get_config_snapshot：实现M4 管理台只读查询、审计与工具开关持久化对应逻辑。

        Args:
            snapshot_id: 参数。（int）

        Returns:
            dict[str, Any] | None。
        """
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
        """replace_tool_toggles：实现M4 管理台只读查询、审计与工具开关持久化对应逻辑。

        Args:
            toggles: 参数。（dict[str, bool]）
            actor: 参数。（str）

        Returns:
            None。
        """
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
        """replace_tool_policies：实现M4 管理台只读查询、审计与工具开关持久化对应逻辑。

        Args:
            policies: 参数。（list[dict[str, Any]]）
            actor: 参数。（str）

        Returns:
            None。
        """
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
        """insert_config_snapshot：实现M4 管理台只读查询、审计与工具开关持久化对应逻辑。

        Args:
            version_hash: 参数。（str）
            payload: 参数。（dict[str, Any]）
            actor: 参数。（str）

        Returns:
            dict[str, Any]。
        """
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
        return {**_row(row), "payload": _loads_json(row["payload"])}

    async def list_config_snapshots(self, limit: int = 20) -> list[dict[str, Any]]:
        """list_config_snapshots：实现M4 管理台只读查询、审计与工具开关持久化对应逻辑。

        Args:
            limit: 参数。（int）

        Returns:
            list[dict[str, Any]]。
        """
        limit = max(1, min(100, limit))
        rows = await self._pool.fetch(
            """
            SELECT id, version_hash, payload, created_by, created_at
            FROM config_snapshots ORDER BY id DESC LIMIT $1
            """,
            limit,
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
        """record_admin_audit：实现M4 管理台只读查询、审计与工具开关持久化对应逻辑。

        Args:
            actor: 参数。（str）
            action: 参数。（str）
            target: 参数。（str | None）
            status: 参数。（str）
            detail: 参数。（dict[str, Any] | None）

        Returns:
            None。
        """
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
        """load_tool_toggles：实现M4 管理台只读查询、审计与工具开关持久化对应逻辑。

        Returns:
            dict[str, bool]。
        """
        rows = await self._pool.fetch("SELECT tool_name, enabled FROM tool_settings")
        return {str(row["tool_name"]): bool(row["enabled"]) for row in rows}

    async def set_tool_toggle(
        self, tool_name: str, enabled: bool, actor: str
    ) -> None:
        """set_tool_toggle：实现M4 管理台只读查询、审计与工具开关持久化对应逻辑。

        Args:
            tool_name: 工具名称。（str）
            enabled: 参数。（bool）
            actor: 参数。（str）

        Returns:
            None。
        """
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
