"""Read-only PostgreSQL admin observability queries."""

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
        try:
            loaded: object = json.loads(value)
            if isinstance(loaded, dict):
                return cast(dict[str, Any], loaded)
            if isinstance(loaded, list):
                return cast(list[Any], loaded)
            return {}
        except ValueError:
            return {}
    return {}


class PostgresAdminObservabilityRepository:
    """Own dashboard, queue, usage and audit reads without config writes."""

    def __init__(self, pool: asyncpg.Pool) -> None:
        self._pool = pool

    async def overview(self) -> dict[str, Any]:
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
        if row is None:
            raise RuntimeError("admin overview query returned no row")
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

    async def list_jobs(self, limit: int = 50) -> dict[str, Any]:
        safe_limit = max(1, min(200, limit))
        turn_jobs = await self._pool.fetch(
            """
            SELECT id, request_id, scope_type, scope_id, user_id, status,
                   attempts, max_attempts, next_retry_at, last_error,
                   created_at, updated_at
            FROM turn_jobs ORDER BY id DESC LIMIT $1
            """,
            safe_limit,
        )
        extract_jobs = await self._pool.fetch(
            """
            SELECT id, memory_id, scope_type, scope_id, user_id, request_id,
                   status, attempts, max_attempts, next_retry_at, last_error,
                   created_at, updated_at
            FROM graph_extract_jobs ORDER BY id DESC LIMIT $1
            """,
            safe_limit,
        )
        outbox = await self._pool.fetch(
            """
            SELECT id, memory_id, scope_type, scope_id, status, attempts,
                   max_attempts, next_retry_at, last_error, created_at, updated_at
            FROM graph_outbox ORDER BY id DESC LIMIT $1
            """,
            safe_limit,
        )
        return {
            "turn_jobs": [_row(row) for row in turn_jobs],
            "graph_extract_jobs": [_row(row) for row in extract_jobs],
            "graph_outbox": [_row(row) for row in outbox],
        }

    async def list_approvals(
        self, status: str | None = None, limit: int = 100
    ) -> list[dict[str, Any]]:
        safe_limit = max(1, min(200, limit))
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
                safe_limit,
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
                safe_limit,
            )
        return [_row(row) for row in rows]

    async def recent_tool_audit(self, limit: int = 100) -> list[dict[str, Any]]:
        safe_limit = max(1, min(300, limit))
        rows = await self._pool.fetch(
            """
            SELECT id, request_id, scope_type, scope_id, user_id, tool_name,
                   arguments_hash, arguments_preview, status, approval_id,
                   error_type, latency_ms, result_summary, created_at
            FROM tool_audit_logs ORDER BY id DESC LIMIT $1
            """,
            safe_limit,
        )
        return [_row(row) for row in rows]

    async def usage_summary(self, days: int = 7) -> dict[str, Any]:
        safe_days = max(1, min(90, days))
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
            safe_days,
        )
        return {"days": safe_days, "rows": [_row(row) for row in rows]}

    async def recent_admin_audit(
        self, limit: int = 100
    ) -> list[dict[str, Any]]:
        safe_limit = max(1, min(200, limit))
        rows = await self._pool.fetch(
            """
            SELECT id, actor, action, target, status, detail, created_at
            FROM admin_audit_logs ORDER BY id DESC LIMIT $1
            """,
            safe_limit,
        )
        return [
            {**_row(row), "detail": _loads_json(row["detail"])} for row in rows
        ]
