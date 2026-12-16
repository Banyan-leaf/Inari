from __future__ import annotations

import unittest
from uuid import uuid4

import asyncpg

from adapters.driven.persistence.postgres_memory import PostgresMemoryStore
from ports.memory import MemoryScope
from scripts.migrate import apply_migrations
from shared.db_settings import PostgresSettings
from shared.memory_settings import MemorySettings
from units.MemoryUnit.retrieval import HybridMemoryRetriever


class MemoryPostgresIntegrationTest(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self) -> None:
        settings = PostgresSettings.from_env()
        self.pool = await asyncpg.create_pool(**settings.connect_kwargs(), min_size=1, max_size=2)
        async with self.pool.acquire() as conn:
            await apply_migrations(conn, verbose=False)
        self.store = PostgresMemoryStore(self.pool)
        self.scope = MemoryScope("group", f"test-{uuid4()}")
        self.other_scope = MemoryScope("group", f"test-{uuid4()}")

    async def asyncTearDown(self) -> None:
        scope_ids = [self.scope.id, self.other_scope.id]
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

    async def test_messages_scope_and_hybrid_search(self) -> None:
        first_message = await self.store.add_message(
            scope=self.scope, user_id="123", role="user", content="我喜欢喝咖啡"
        )
        second_message = await self.store.add_message(
            scope=self.scope,
            user_id="123",
            role="assistant",
            content="记住了",
            reasoning_content="assistant thinking",
        )
        await self.store.add_message(
            scope=self.other_scope, user_id="123", role="user", content="另一个群的咖啡消息"
        )

        recent = await self.store.recent_messages(self.scope, limit=10)
        self.assertEqual([m.id for m in recent], [first_message.id, second_message.id])
        self.assertEqual(recent[0].content, "我喜欢喝咖啡")
        self.assertEqual(recent[1].reasoning_content, "assistant thinking")

        coffee = await self.store.add_memory(
            scope=self.scope,
            content="用户喜欢喝美式咖啡",
            kind="preference",
            subject_user_id="123",
            embedding=[1.0, 0.0, 0.0],
            embedding_model="fake-3",
            importance=0.8,
            confidence=0.9,
            source_message_ids=[first_message.id],
            reasoning_content="memory thinking",
        )
        self.assertEqual(coffee.reasoning_content, "memory thinking")
        city = await self.store.add_memory(
            scope=self.scope,
            content="用户住在上海",
            embedding=[0.0, 1.0, 0.0],
            embedding_model="fake-3",
        )
        leaked = await self.store.add_memory(
            scope=self.other_scope,
            content="用户喜欢喝美式咖啡",
            embedding=[1.0, 0.0, 0.0],
            embedding_model="fake-3",
        )

        vector_hits = await self.store.vector_search(
            self.scope, [0.98, 0.02, 0.0], limit=10, embedding_model="fake-3"
        )
        self.assertEqual(vector_hits[0].memory.id, coffee.id)
        self.assertIn(city.id, {hit.memory.id for hit in vector_hits})
        self.assertNotIn(leaked.id, {hit.memory.id for hit in vector_hits})

        keyword_hits = await self.store.keyword_search(
            self.scope, ["咖啡", "美式咖啡"], limit=10
        )
        self.assertEqual(keyword_hits[0].memory.id, coffee.id)
        self.assertNotIn(leaked.id, {hit.memory.id for hit in keyword_hits})

        retriever = HybridMemoryRetriever(
            self.store,
            MemorySettings(top_k=2, candidate_limit=10),
        )
        hybrid_hits = await retriever.retrieve(
            self.scope,
            "请问我之前说过喜欢喝什么咖啡？",
            query_embedding=[0.95, 0.05, 0.0],
            query_embedding_model="fake-3",
        )
        self.assertTrue(hybrid_hits)
        self.assertIn(coffee.id, {hit.memory.id for hit in hybrid_hits})
        self.assertNotIn(leaked.id, {hit.memory.id for hit in hybrid_hits})
        self.assertIn("咖啡", hybrid_hits[0].memory.content)

        await self.store.upsert_summary(
            self.scope,
            "用户喜欢美式咖啡，住在上海。",
            20,
            through_message_id=second_message.id,
        )
        self.assertEqual(
            await self.store.get_summary(self.scope), "用户喜欢美式咖啡，住在上海。"
        )
        summary_record = await self.store.get_summary_record(self.scope)
        self.assertEqual(summary_record.through_message_id, second_message.id)
        self.assertEqual(summary_record.token_count, 20)

        memory_ids = [hit.memory.id for hit in hybrid_hits]
        await self.store.log_retrieval(
            scope=self.scope,
            query_text="喜欢什么咖啡",
            memory_ids=memory_ids,
            scores={"sources": [hit.sources for hit in hybrid_hits]},
            injected_tokens=42,
        )

        self.assertTrue(await self.store.deactivate_memory(self.scope, coffee.id))
        self.assertFalse(await self.store.deactivate_memory(self.scope, coffee.id))
        after = await self.store.vector_search(
            self.scope, [0.98, 0.02, 0.0], limit=10, embedding_model="fake-3"
        )
        self.assertNotIn(coffee.id, {hit.memory.id for hit in after})

        listed = await self.store.list_memories(self.scope, include_inactive=True)
        self.assertEqual({memory.id for memory in listed}, {coffee.id, city.id})
        self.assertFalse(next(m for m in listed if m.id == coffee.id).is_active)


    async def test_week_old_memory_remains_retrievable(self) -> None:
        memory = await self.store.add_memory(
            scope=self.scope,
            content="用户喜欢喝美式咖啡",
            kind="preference",
            subject_user_id="123",
            embedding=[1.0, 0.0, 0.0],
            embedding_model="fake-3",
            importance=0.8,
            confidence=0.9,
        )
        async with self.pool.acquire() as conn:
            await conn.execute(
                """
                UPDATE memories
                SET created_at = now() - interval '8 days',
                    valid_from = now() - interval '8 days'
                WHERE id = $1
                """,
                memory.id,
            )
            is_old = await conn.fetchval(
                "SELECT created_at < now() - interval '7 days' FROM memories WHERE id = $1",
                memory.id,
            )
        self.assertTrue(is_old)

        retriever = HybridMemoryRetriever(
            self.store,
            MemorySettings(top_k=3, candidate_limit=10),
        )
        hits = await retriever.retrieve(
            self.scope,
            "我现在还记得什么咖啡偏好？",
            query_embedding=[0.98, 0.02, 0.0],
            query_embedding_model="fake-3",
        )
        self.assertIn(memory.id, {hit.memory.id for hit in hits})

    async def test_hnsw_index_and_1024_vector_search(self) -> None:
        async with self.pool.acquire() as conn:
            index_exists = await conn.fetchval(
                "SELECT 1 FROM pg_indexes WHERE tablename = 'memories' AND indexname = 'memories_embedding_1024_hnsw_idx'"
            )
        self.assertEqual(index_exists, 1)

        vector = [0.0] * 1024
        vector[0] = 1.0
        memory = await self.store.add_memory(
            scope=self.scope,
            content="用户喜欢喝美式咖啡",
            embedding=vector,
            embedding_model="fake-1024",
        )
        hits = await self.store.vector_search(
            self.scope,
            vector,
            limit=5,
            embedding_model="fake-1024",
        )
        self.assertIn(memory.id, {hit.memory.id for hit in hits})

if __name__ == "__main__":
    unittest.main()
