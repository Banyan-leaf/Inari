from __future__ import annotations

import unittest
from uuid import uuid4

import asyncpg

from adapters.driven.persistence.postgres_tools import PostgresToolRepository
from ports.memory import MemoryScope
from ports.tools import ToolContext, ToolManifest, ToolResult
from scripts.migrate import apply_migrations
from shared.db_settings import PostgresSettings
from shared.tool_settings import ToolSettings
from units.ToolUnit.manager import McpManager


class ApprovalDemoTool:
    manifest = ToolManifest(
        name="write_demo",
        description="approval flow demo",
        parameters={
            "type": "object",
            "properties": {"text": {"type": "string"}},
            "required": ["text"],
            "additionalProperties": False,
        },
        risk="write",
        requires_approval=True,
    )

    async def execute(self, arguments, context) -> ToolResult:
        return ToolResult(True, f"wrote:{arguments['text']}")


class ToolRepositoryIntegrationTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        pool = await asyncpg.create_pool(
            **PostgresSettings.from_env().connect_kwargs(), min_size=1, max_size=2
        )
        self.pool = pool
        async with self.pool.acquire() as conn:
            await apply_migrations(conn, verbose=False)
        self.scope = MemoryScope("group", f"test-tools-{uuid4()}")
        self.repo = PostgresToolRepository(self.pool)
        self.manager = McpManager(
            store=self.repo,
            settings=ToolSettings(approval_timeout_seconds=300),
        )
        self.manager.register(ApprovalDemoTool())
        self.context = ToolContext(
            scope=self.scope,
            user_id="u1",
            request_id="req-1",
            is_admin=True,
        )

    async def asyncTearDown(self) -> None:
        async with self.pool.acquire() as conn:
            await conn.execute(
                "DELETE FROM tool_audit_logs WHERE scope_type=$1 AND scope_id=$2",
                self.scope.type,
                self.scope.id,
            )
            await conn.execute(
                "DELETE FROM tool_approvals WHERE scope_type=$1 AND scope_id=$2",
                self.scope.type,
                self.scope.id,
            )
        await self.pool.close()

    async def _approvals(self):
        return await self.pool.fetch(
            "SELECT id, status, decided_by_user_id FROM tool_approvals WHERE scope_type=$1 AND scope_id=$2 ORDER BY created_at",
            self.scope.type,
            self.scope.id,
        )

    async def test_approval_create_approve_consume_deny_and_expire(self) -> None:
        first = await self.manager.execute_tool_call(
            "write_demo", '{"text":"hello"}', self.context
        )
        self.assertEqual(first.error_type, "ApprovalRequired")
        self.assertIsNotNone(first.approval_id)
        approvals = await self._approvals()
        self.assertEqual(len(approvals), 1)
        self.assertEqual(approvals[0]["status"], "pending")
        approval_id = str(approvals[0]["id"])
        pending = await self.repo.list_pending(self.scope)
        self.assertEqual([item.id for item in pending], [approvals[0]["id"]])

        reply = await self.manager.approve_tool(approval_id, "admin-1")
        self.assertIn("已批准", reply)
        approvals = await self._approvals()
        self.assertEqual(approvals[0]["status"], "approved")
        self.assertEqual(approvals[0]["decided_by_user_id"], "admin-1")

        second = await self.manager.execute_tool_call(
            "write_demo", '{"text":"hello"}', self.context
        )
        self.assertTrue(second.ok)
        self.assertEqual(second.content, "wrote:hello")
        approvals = await self._approvals()
        self.assertEqual(approvals[0]["status"], "consumed")

        third_context = ToolContext(
            scope=self.scope,
            user_id="u1",
            request_id="req-2",
            is_admin=True,
        )
        third = await self.manager.execute_tool_call(
            "write_demo", '{"text":"hello"}', third_context
        )
        self.assertEqual(third.error_type, "ApprovalRequired")
        approvals = await self._approvals()
        self.assertEqual(len(approvals), 2)
        second_id = approvals[1]["id"]
        reply = await self.manager.deny_tool(str(second_id), "admin-2")
        self.assertIn("已拒绝", reply)
        approvals = await self._approvals()
        self.assertEqual(approvals[1]["status"], "denied")

        fourth_context = ToolContext(
            scope=self.scope,
            user_id="u1",
            request_id="req-3",
            is_admin=True,
        )
        fourth = await self.manager.execute_tool_call(
            "write_demo", '{"text":"hello"}', fourth_context
        )
        self.assertEqual(fourth.error_type, "ApprovalRequired")
        approvals = await self._approvals()
        expired_id = approvals[2]["id"]
        async with self.pool.acquire() as conn:
            await conn.execute(
                "UPDATE tool_approvals SET expires_at = now() - interval '1 minute' WHERE id = $1",
                expired_id,
            )
        reply = await self.manager.approve_tool(str(expired_id), "admin-3")
        self.assertIn("不存在、已处理或已过期", reply)
        await self.repo.expire_overdue(self.scope)
        expired = await self.pool.fetchrow(
            "SELECT status FROM tool_approvals WHERE id = $1", expired_id
        )
        self.assertEqual(expired["status"], "expired")
        self.assertEqual(await self.repo.list_pending(self.scope), [])

        audits = await self.pool.fetch(
            "SELECT status, approval_id, error_type FROM tool_audit_logs WHERE scope_type=$1 AND scope_id=$2 ORDER BY id",
            self.scope.type,
            self.scope.id,
        )
        statuses = [row["status"] for row in audits]
        self.assertEqual(
            statuses,
            [
                "approval_required",
                "approved",
                "succeeded",
                "approval_required",
                "denied",
                "approval_required",
            ],
        )
        self.assertTrue(all(row["approval_id"] is not None for row in audits))


if __name__ == "__main__":
    unittest.main()
