#!/usr/bin/env python3
# Inari · 工具审批与审计的 PostgreSQL 仓储
# 文件：system/adapters/driven/persistence/postgres_tools.py
# 版本：随 Inari 仓库统一管理
# 依赖：asyncpg, ports.memory, ports.tools, uuid
# 联动：被 composition.runtime, tests.integration.test_tools_postgres 导入
# 层级：Adapter — Driven / persistence
"""工具审批与审计的 PostgreSQL 仓储。"""

from __future__ import annotations

from uuid import UUID, uuid4

import asyncpg

from ports.memory import MemoryScope
from ports.tools import ToolAuditRecord, ToolApproval


# ============================================================================
# 1. 主要实现
# ============================================================================
def _scope_from_row(row: asyncpg.Record) -> MemoryScope:
    """_scope_from_row：工具审批与审计的 PostgreSQL 仓储的内部辅助操作。

    Args:
        row: 参数。（asyncpg.Record）

    Returns:
        MemoryScope。
    """
    return MemoryScope(type=row["scope_type"], id=row["scope_id"])


def _updated_count(status: str) -> int:
    """_updated_count：工具审批与审计的 PostgreSQL 仓储的内部辅助操作。

    Args:
        status: 参数。（str）

    Returns:
        int。
    """
    try:
        return int(status.rsplit(" ", 1)[-1])
    except (ValueError, IndexError):
        return 0


def _row_to_approval(row: asyncpg.Record) -> ToolApproval:
    """_row_to_approval：工具审批与审计的 PostgreSQL 仓储的内部辅助操作。

    Args:
        row: 参数。（asyncpg.Record）

    Returns:
        ToolApproval。
    """
    return ToolApproval(
        id=row["id"],
        request_id=row["request_id"],
        scope=_scope_from_row(row),
        user_id=str(row["user_id"]),
        tool_name=str(row["tool_name"]),
        arguments_hash=str(row["arguments_hash"]),
        arguments_preview=str(row["arguments_preview"] or ""),
        status=str(row["status"]),
        decided_by_user_id=row["decided_by_user_id"],
        decided_at=row["decided_at"],
        expires_at=row["expires_at"],
        created_at=row["created_at"],
        request_text=row["request_text"],
        request_is_admin=bool(row["request_is_admin"]),
        confirmation_code=row["confirmation_code"],
    )


class PostgresToolRepository:
    """PostgresToolRepository：工具审批与审计的 PostgreSQL 仓储。"""
    def __init__(self, pool: asyncpg.Pool) -> None:
        """初始化实例。"""
        self._pool = pool

    async def find_approved(
        self,
        *,
        scope: MemoryScope,
        user_id: str,
        tool_name: str,
        arguments_hash: str,
    ) -> ToolApproval | None:
        """find_approved：实现工具审批与审计的 PostgreSQL 仓储对应逻辑。

        Args:
            scope: 记忆作用域。（MemoryScope）
            user_id: QQ 用户 ID。（str）
            tool_name: 工具名称。（str）
            arguments_hash: 参数。（str）

        Returns:
            ToolApproval | None。
        """
        row = await self._pool.fetchrow(
            """
            SELECT *
            FROM tool_approvals
            WHERE scope_type = $1
              AND scope_id = $2
              AND user_id = $3
              AND tool_name = $4
              AND arguments_hash = $5
              AND status = 'approved'
              AND expires_at > now()
            ORDER BY created_at DESC
            LIMIT 1
            """,
            scope.type,
            scope.id,
            user_id,
            tool_name,
            arguments_hash,
        )
        return _row_to_approval(row) if row is not None else None

    async def create_pending(
        self,
        *,
        request_id: str | None,
        scope: MemoryScope,
        user_id: str,
        tool_name: str,
        arguments_hash: str,
        arguments_preview: str,
        timeout_seconds: int,
        request_text: str | None = None,
        request_is_admin: bool = False,
        confirmation_code: str | None = None,
    ) -> ToolApproval:
        """create_pending：实现工具审批与审计的 PostgreSQL 仓储对应逻辑。

        Args:
            request_id: 参数。（str | None）
            scope: 记忆作用域。（MemoryScope）
            user_id: QQ 用户 ID。（str）
            tool_name: 工具名称。（str）
            arguments_hash: 参数。（str）
            arguments_preview: 参数。（str）
            timeout_seconds: 参数。（int）
            request_text: 参数。（str | None）
            request_is_admin: 参数。（bool）
            confirmation_code: 参数。（str | None）

        Returns:
            ToolApproval。
        """
        approval_id = uuid4()
        row = await self._pool.fetchrow(
            """
            INSERT INTO tool_approvals
                (id, request_id, scope_type, scope_id, user_id, tool_name,
                 arguments_hash, arguments_preview, status, expires_at,
                 request_text, request_is_admin, confirmation_code)
            VALUES ($1, $2, $3, $4, $5, $6, $7, $8, 'pending',
                    now() + ($9 * interval '1 second'), $10, $11, $12)
            RETURNING *
            """,
            approval_id,
            request_id,
            scope.type,
            scope.id,
            user_id,
            tool_name,
            arguments_hash,
            arguments_preview,
            max(1, int(timeout_seconds)),
            request_text,
            bool(request_is_admin),
            confirmation_code,
        )
        if row is None:
            raise RuntimeError("tool approval insert did not return a row")
        return _row_to_approval(row)

    async def consume_approval(self, approval_id: UUID) -> bool:
        """consume_approval：实现工具审批与审计的 PostgreSQL 仓储对应逻辑。

        Args:
            approval_id: 参数。（UUID）

        Returns:
            bool。
        """
        status = await self._pool.execute(
            """
            UPDATE tool_approvals
            SET status = 'consumed', updated_at = now()
            WHERE id = $1
              AND status = 'approved'
              AND expires_at > now()
            """,
            approval_id,
        )
        return status.endswith(" 1")

    async def decide_approval(
        self, approval_id: UUID, status: str, admin_user_id: str
    ) -> bool:
        """decide_approval：实现工具审批与审计的 PostgreSQL 仓储对应逻辑。

        Args:
            approval_id: 参数。（UUID）
            status: 参数。（str）
            admin_user_id: 参数。（str）

        Returns:
            bool。
        """
        if status not in ("approved", "denied"):
            raise ValueError("approval decision must be approved or denied")
        await self.expire_overdue()
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                row = await conn.fetchrow(
                    """
                    UPDATE tool_approvals
                    SET status = $2,
                        decided_by_user_id = $3,
                        decided_at = now(),
                        updated_at = now()
                    WHERE id = $1
                      AND status = 'pending'
                      AND expires_at > now()
                    RETURNING *
                    """,
                    approval_id,
                    status,
                    admin_user_id,
                )
                if row is None:
                    return False
                await conn.execute(
                    """
                    INSERT INTO tool_audit_logs
                        (request_id, scope_type, scope_id, user_id, tool_name,
                         arguments_hash, arguments_preview, status, approval_id,
                         error_type, latency_ms, result_summary)
                    VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, NULL, 0, $10)
                    """,
                    row["request_id"],
                    row["scope_type"],
                    row["scope_id"],
                    row["user_id"],
                    row["tool_name"],
                    row["arguments_hash"],
                    row["arguments_preview"],
                    status,
                    row["id"],
                    "approval decision",
                )
                return True

    async def expire_overdue(
        self, scope: MemoryScope | None = None
    ) -> int:
        """expire_overdue：实现工具审批与审计的 PostgreSQL 仓储对应逻辑。

        Args:
            scope: 记忆作用域。（MemoryScope | None）

        Returns:
            int。
        """
        if scope is None:
            status = await self._pool.execute(
                """
                UPDATE tool_approvals
                SET status = 'expired', updated_at = now()
                WHERE status IN ('pending', 'approved')
                  AND expires_at <= now()
                """
            )
        else:
            status = await self._pool.execute(
                """
                UPDATE tool_approvals
                SET status = 'expired', updated_at = now()
                WHERE scope_type = $1
                  AND scope_id = $2
                  AND status IN ('pending', 'approved')
                  AND expires_at <= now()
                """,
                scope.type,
                scope.id,
            )
        return _updated_count(status)

    async def list_pending(
        self, scope: MemoryScope | None = None, limit: int = 20
    ) -> list[ToolApproval]:
        """list_pending：实现工具审批与审计的 PostgreSQL 仓储对应逻辑。

        Args:
            scope: 记忆作用域。（MemoryScope | None）
            limit: 参数。（int）

        Returns:
            list[ToolApproval]。
        """
        if limit <= 0:
            return []
        await self.expire_overdue(scope)
        if scope is None:
            rows = await self._pool.fetch(
                """
                SELECT * FROM tool_approvals
                WHERE status = 'pending'
                  AND expires_at > now()
                ORDER BY expires_at ASC, created_at ASC
                LIMIT $1
                """,
                limit,
            )
        else:
            rows = await self._pool.fetch(
                """
                SELECT * FROM tool_approvals
                WHERE scope_type = $1
                  AND scope_id = $2
                  AND status = 'pending'
                  AND expires_at > now()
                ORDER BY expires_at ASC, created_at ASC
                LIMIT $3
                """,
                scope.type,
                scope.id,
                limit,
            )
        return [_row_to_approval(row) for row in rows]

    async def get_approval(self, approval_id: UUID) -> ToolApproval | None:
        """get_approval：实现工具审批与审计的 PostgreSQL 仓储对应逻辑。

        Args:
            approval_id: 参数。（UUID）

        Returns:
            ToolApproval | None。
        """
        row = await self._pool.fetchrow(
            "SELECT * FROM tool_approvals WHERE id = $1", approval_id
        )
        return _row_to_approval(row) if row is not None else None

    async def record_tool_audit(self, record: ToolAuditRecord) -> None:
        """record_tool_audit：实现工具审批与审计的 PostgreSQL 仓储对应逻辑。

        Args:
            record: 参数。（ToolAuditRecord）

        Returns:
            None。
        """
        await self._pool.execute(
            """
            INSERT INTO tool_audit_logs
                (request_id, scope_type, scope_id, user_id, tool_name,
                 arguments_hash, arguments_preview, status, approval_id,
                 error_type, latency_ms, result_summary)
            VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12)
            """,
            record.request_id,
            record.scope.type,
            record.scope.id,
            record.user_id,
            record.tool_name,
            record.arguments_hash,
            record.arguments_preview,
            record.status,
            record.approval_id,
            record.error_type,
            max(0, int(record.latency_ms)),
            record.result_summary,
        )
