#!/usr/bin/env python3
# Inari · test_admin_repo
# 文件：system/tests/integration/test_admin_repo.py
# 版本：随 Inari 仓库统一管理
# 依赖：adapters.driven.persistence.postgres_admin, ports.memory, scripts.migrate, tests.integration._test_db, unittest, uuid
# 联动：无直接导入方
# 层级：Test — 单元/集成测试

"""测试模块：system/tests/integration/test_admin_repo.py。"""
from __future__ import annotations

import unittest
from uuid import uuid4

from adapters.driven.persistence.postgres_admin import PostgresAdminRepository
from ports.memory import MemoryScope
from scripts.migrate import apply_migrations
from tests.integration._test_db import create_test_pool


# ============================================================================
# 1. 主要实现
# ============================================================================
class AdminRepositoryIntegrationTest(unittest.IsolatedAsyncioTestCase):
    """AdminRepositoryIntegrationTest：测试用例集合。"""
    async def asyncSetUp(self) -> None:
        """asyncSetUp：实现test_admin_repo对应逻辑。

        Returns:
            None。
        """
        self.pool = await create_test_pool(min_size=1, max_size=2)
        async with self.pool.acquire() as conn:
            await apply_migrations(conn, verbose=False)
        self.repo = PostgresAdminRepository(self.pool)
        self.scope = MemoryScope("group", f"test-admin-{uuid4()}")
        self.memory_id = uuid4()
        self.actor = f"test-admin-actor-{uuid4()}"
        self.actor_cleanup = f"test-admin-actor-{uuid4()}"
        self.approval_id = uuid4()
        self.tool_name = f"test-admin-toggle-{uuid4().hex}"
        self.policy_tool_name = f"test-admin-policy-{uuid4().hex}"
        self.mcp_name = f"test-mcp-{uuid4().hex[:12]}"

    async def asyncTearDown(self) -> None:
        """asyncTearDown：实现test_admin_repo对应逻辑。

        Returns:
            None。
        """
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
            await conn.execute(
                "DELETE FROM memories WHERE scope_type=$1 AND scope_id=$2",
                self.scope.type,
                self.scope.id,
            )
            await conn.execute(
                "DELETE FROM admin_audit_logs WHERE actor = ANY($1::text[])",
                [self.actor, self.actor_cleanup],
            )
            await conn.execute(
                "DELETE FROM tool_settings WHERE tool_name=$1", self.tool_name
            )
            await conn.execute(
                "DELETE FROM tool_policies WHERE scope_type=$1 AND scope_id=$2 AND tool_name=$3",
                self.scope.type,
                self.scope.id,
                self.policy_tool_name,
            )
            await conn.execute(
                "DELETE FROM config_snapshots WHERE created_by = ANY($1::text[])",
                [self.actor, self.actor_cleanup],
            )
            await conn.execute(
                "DELETE FROM mcp_servers WHERE name=$1", self.mcp_name
            )
        await self.pool.close()

    async def test_admin_lists_audit_and_toggle_persistence(self) -> None:
        """测试用例：test_admin_lists_audit_and_toggle_persistence。"""
        async with self.pool.acquire() as conn:
            await conn.execute(
                """
                INSERT INTO memories (id, scope_type, scope_id, subject_user_id, kind, content)
                VALUES ($1, $2, $3, 'u-admin', 'fact', 'admin repository test memory')
                """,
                self.memory_id,
                self.scope.type,
                self.scope.id,
            )
            await conn.execute(
                """
                INSERT INTO tool_approvals
                    (id, request_id, scope_type, scope_id, user_id, tool_name,
                     arguments_hash, arguments_preview, status, expires_at)
                VALUES ($1, 'admin-req', $2, $3, 'u-admin', 'write_demo',
                        'hash-admin', '{}', 'pending', now() + interval '5 minutes')
                """,
                self.approval_id,
                self.scope.type,
                self.scope.id,
            )
            await conn.execute(
                """
                INSERT INTO tool_audit_logs
                    (request_id, scope_type, scope_id, user_id, tool_name,
                     arguments_hash, arguments_preview, status, error_type)
                VALUES ('admin-req', $1, $2, 'u-admin', 'write_demo',
                        'hash-admin', '{}', 'succeeded', NULL)
                """,
                self.scope.type,
                self.scope.id,
            )
        await self.repo.record_admin_audit(
            actor=self.actor,
            action="tool_toggle",
            target=self.tool_name,
            status="ok",
            detail={"enabled": True},
        )

        memories = await self.repo.list_memories(
            scope_type=self.scope.type,
            scope_id=self.scope.id,
            include_inactive=True,
        )
        self.assertEqual([item["id"] for item in memories], [str(self.memory_id)])
        approvals = await self.repo.list_approvals(status="pending")
        self.assertIn(str(self.approval_id), [item["id"] for item in approvals])
        audits = await self.repo.recent_tool_audit()
        self.assertTrue(
            any(
                item["request_id"] == "admin-req"
                and item["scope_id"] == self.scope.id
                for item in audits
            )
        )
        admin_audits = await self.repo.recent_admin_audit()
        self.assertTrue(
            any(
                item["actor"] == self.actor
                and item["action"] == "tool_toggle"
                and item["detail"].get("enabled") is True
                for item in admin_audits
            )
        )
        overview = await self.repo.overview()
        self.assertGreaterEqual(overview["queues"].get("tool_approvals", {}).get("pending", 0), 1)

        self.assertNotIn(self.tool_name, await self.repo.load_tool_toggles())
        await self.repo.set_tool_toggle(self.tool_name, False, self.actor_cleanup)
        self.assertFalse((await self.repo.load_tool_toggles())[self.tool_name])
        await self.repo.set_tool_toggle(self.tool_name, True, self.actor_cleanup)
        self.assertTrue((await self.repo.load_tool_toggles())[self.tool_name])

    async def test_mcp_server_rows_crud(self) -> None:
        """测试用例：test_mcp_server_rows_crud。"""
        config = {
            "name": self.mcp_name,
            "transport": "http",
            "url": "http://127.0.0.1:9000/mcp",
            "env": {"EXAMPLE_TOKEN": "secret"},
            "headers": {"Authorization": "Bearer secret"},
            "enabled": True,
            "allowed_scopes": ["group", "private"],
        }
        await self.repo.upsert_mcp_server(
            name=self.mcp_name, config=config, enabled=True, actor=self.actor
        )
        async with self.pool.acquire() as conn:
            raw = await conn.fetchrow(
                "SELECT config FROM mcp_servers WHERE name=$1", self.mcp_name
            )
        self.assertIn("enc", raw["config"])
        self.assertNotIn("Authorization", raw["config"])
        rows = await self.repo.list_mcp_server_rows()
        row = next(item for item in rows if item["name"] == self.mcp_name)
        self.assertTrue(row["enabled"])
        self.assertEqual(row["config"]["headers"]["Authorization"], "Bearer secret")
        self.assertTrue(await self.repo.set_mcp_server_enabled(self.mcp_name, False, self.actor))
        rows = await self.repo.list_mcp_server_rows()
        row = next(item for item in rows if item["name"] == self.mcp_name)
        self.assertFalse(row["enabled"])
        self.assertTrue(await self.repo.delete_mcp_server(self.mcp_name))
        self.assertFalse(
            any(item["name"] == self.mcp_name for item in await self.repo.list_mcp_server_rows())
        )

    async def test_tool_policy_and_config_snapshot_facade(self) -> None:
        await self.repo.upsert_tool_policy(
            scope_type=self.scope.type,
            scope_id=self.scope.id,
            tool_name=self.policy_tool_name,
            decision="allow",
            require_approval=True,
            rate_limit_per_minute=7,
            actor=self.actor,
        )
        policies = await self.repo.list_tool_policies()
        policy = next(
            item
            for item in policies
            if item["scope_id"] == self.scope.id
            and item["tool_name"] == self.policy_tool_name
        )
        self.assertEqual(policy["decision"], "allow")
        self.assertTrue(policy["require_approval"])

        snapshot = await self.repo.insert_config_snapshot(
            version_hash=f"test-{uuid4().hex}",
            payload={"tools": {self.policy_tool_name: True}},
            actor=self.actor,
        )
        loaded = await self.repo.get_config_snapshot(int(snapshot["id"]))
        self.assertIsNotNone(loaded)
        assert loaded is not None
        self.assertTrue(loaded["payload"]["tools"][self.policy_tool_name])
        listed = await self.repo.list_config_snapshots(limit=100)
        self.assertIn(snapshot["id"], {item["id"] for item in listed})

        self.assertTrue(
            await self.repo.delete_tool_policy(
                self.scope.type, self.scope.id, self.policy_tool_name
            )
        )


if __name__ == "__main__":
    unittest.main()
