from __future__ import annotations

import unittest
from uuid import uuid4

import asyncpg

from adapters.driven.persistence.postgres_memory import PostgresMemoryStore
from ports.memory import MemoryScope
from ports.memory_admin import MemoryCommandRequest
from scripts.migrate import apply_migrations
from shared.db_settings import PostgresSettings
from units.MemoryUnit.commands import MemoryCommandService


class MemoryAdminIntegrationTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        settings = PostgresSettings.from_env()
        self.pool = await asyncpg.create_pool(
            **settings.connect_kwargs(), min_size=1, max_size=2
        )
        async with self.pool.acquire() as conn:
            await apply_migrations(conn, verbose=False)
        self.store = PostgresMemoryStore(self.pool)
        self.commands = MemoryCommandService(self.store)
        self.group_scope = MemoryScope("group", f"test-{uuid4()}")
        self.private_scope = MemoryScope("private", f"test-{uuid4()}")

    async def asyncTearDown(self) -> None:
        scope_ids = [self.group_scope.id, self.private_scope.id]
        async with self.pool.acquire() as conn:
            for table in ("graph_outbox", "graph_extract_jobs", "graph_relations"):
                await conn.execute(
                    f"DELETE FROM {table} WHERE scope_id = ANY($1::text[])", scope_ids
                )
            await conn.execute(
                "DELETE FROM graph_entities WHERE scope_id = ANY($1::text[])", scope_ids
            )
            for table in (
                "turn_jobs",
                "memories",
                "messages",
                "conversation_summaries",
                "retrieval_logs",
                "llm_usage_logs",
            ):
                await conn.execute(
                    f"DELETE FROM {table} WHERE scope_id = ANY($1::text[])", scope_ids
                )
        await self.pool.close()

    async def test_group_commands_only_show_and_forget_own_memories(self) -> None:
        a_memory = await self.store.add_memory(
            scope=self.group_scope,
            content="A 喜欢喝咖啡",
            subject_user_id="111",
        )
        b_memory = await self.store.add_memory(
            scope=self.group_scope,
            content="B 喜欢喝茶",
            subject_user_id="222",
        )

        shown = await self.commands.show_memories(
            MemoryCommandRequest(scope=str(self.group_scope), user_id="111")
        )
        self.assertIn("A 喜欢喝咖啡", shown)
        self.assertNotIn("B 喜欢喝茶", shown)

        reply = await self.commands.forget_me(
            MemoryCommandRequest(scope=str(self.group_scope), user_id="111")
        )
        self.assertIn("1", reply)
        active = await self.store.list_memories(self.group_scope)
        self.assertEqual({memory.id for memory in active}, {b_memory.id})
        inactive = await self.store.list_memories(
            self.group_scope, include_inactive=True
        )
        self.assertFalse(next(m for m in inactive if m.id == a_memory.id).is_active)

        reply = await self.commands.forget_scope(
            MemoryCommandRequest(scope=str(self.group_scope), user_id="111")
        )
        self.assertIn("1", reply)
        self.assertEqual(await self.store.list_memories(self.group_scope), [])

    async def test_private_scope_lists_and_forgets_all_scope_memories(self) -> None:
        await self.store.add_memory(
            scope=self.private_scope,
            content="用户喜欢美式咖啡",
            subject_user_id="111",
        )
        shown = await self.commands.show_memories(
            MemoryCommandRequest(scope=str(self.private_scope), user_id="111")
        )
        self.assertIn("用户喜欢美式咖啡", shown)

        reply = await self.commands.forget_me(
            MemoryCommandRequest(scope=str(self.private_scope), user_id="111")
        )
        self.assertIn("1", reply)
        self.assertEqual(await self.store.list_memories(self.private_scope), [])


if __name__ == "__main__":
    unittest.main()
