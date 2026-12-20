#!/usr/bin/env python3
# Inari · test_memory_postgres
# 文件：system/tests/integration/test_memory_postgres.py
# 版本：随 Inari 仓库统一管理
# 依赖：adapters.driven.persistence.postgres_memory, ports.memory, scripts.migrate, shared.memory_settings, tests.integration._test_db, units.MemoryUnit.retrieval, unittest, uuid
# 联动：无直接导入方
# 层级：Test — 单元/集成测试

"""测试模块：system/tests/integration/test_memory_postgres.py。"""
from __future__ import annotations

import unittest
from uuid import uuid4

from adapters.driven.persistence.postgres_memory import PostgresMemoryStore
from ports.memory import MemoryScope
from scripts.migrate import apply_migrations
from shared.memory_settings import MemorySettings
from units.MemoryUnit.retrieval import HybridMemoryRetriever
from tests.integration._test_db import create_test_pool


# ============================================================================
# 1. 主要实现
# ============================================================================
class MemoryPostgresIntegrationTest(unittest.IsolatedAsyncioTestCase):
    """MemoryPostgresIntegrationTest：测试用例集合。"""
    async def asyncSetUp(self) -> None:
        """asyncSetUp：实现test_memory_postgres对应逻辑。

        Returns:
            None。
        """
        self.pool = await create_test_pool(min_size=1, max_size=2)
        async with self.pool.acquire() as conn:
            await apply_migrations(conn, verbose=False)
        self.store = PostgresMemoryStore(self.pool)
        self.scope = MemoryScope("group", f"test-{uuid4()}")
        self.other_scope = MemoryScope("group", f"test-{uuid4()}")
        self.identity_user_id = f"test-user-{uuid4()}"

    async def asyncTearDown(self) -> None:
        """asyncTearDown：实现test_memory_postgres对应逻辑。

        Returns:
            None。
        """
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
            await conn.execute(
                "DELETE FROM user_aliases WHERE subject_user_id = $1",
                self.identity_user_id,
            )
        await self.pool.close()

    async def test_identity_aliases_and_cross_scope_history(self) -> None:
        alias = f"稻荷测试别名{uuid4().hex[:8]}"
        saved = await self.store.upsert_user_alias(
            alias=alias,
            subject_user_id=self.identity_user_id,
            confidence=0.91,
        )
        self.assertEqual(saved["alias"], alias)

        aliases = await self.store.list_user_aliases(
            subject_user_id=self.identity_user_id
        )
        self.assertEqual([row["alias"] for row in aliases], [alias])

        matches = await self.store.resolve_identity_mentions(f"刚才 {alias} 说了什么？")
        self.assertTrue(
            any(
                match.get("subject_user_id") == self.identity_user_id
                and match.get("alias") == alias
                for match in matches
            )
        )

        current = await self.store.add_message(
            scope=self.scope,
            user_id=self.identity_user_id,
            role="user",
            content="当前群消息",
        )
        other = await self.store.add_message(
            scope=self.other_scope,
            user_id=self.identity_user_id,
            role="user",
            content="其他群消息",
        )
        cross_scope = await self.store.recent_user_messages_excluding_scope(
            self.identity_user_id, self.scope
        )
        self.assertIn(other.id, {message.id for message in cross_scope})
        self.assertNotIn(current.id, {message.id for message in cross_scope})

        group_history = await self.store.recent_group_messages_for_user(
            self.identity_user_id
        )
        self.assertTrue({current.id, other.id}.issubset({m.id for m in group_history}))
        scopes = await self.store.list_user_memory_scopes(self.identity_user_id)
        self.assertTrue({self.scope, self.other_scope}.issubset(set(scopes)))

        self.assertTrue(
            await self.store.deactivate_user_alias(
                alias=alias, subject_user_id=self.identity_user_id
            )
        )
        self.assertEqual(
            await self.store.list_user_aliases(
                subject_user_id=self.identity_user_id
            ),
            [],
        )

    async def test_messages_scope_and_hybrid_search(self) -> None:
        """测试用例：test_messages_scope_and_hybrid_search。"""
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


    async def test_subject_isolated_retrieval_and_exact_lookup(self) -> None:
        """测试用例：test_subject_isolated_retrieval_and_exact_lookup。"""
        a = await self.store.add_memory(
            scope=self.scope,
            content="A用户喜欢喝乌龙茶",
            subject_user_id="111",
            embedding=[1.0, 0.0, 0.0],
            embedding_model="fake-3",
        )
        b = await self.store.add_memory(
            scope=self.scope,
            content="B用户喜欢喝乌龙茶",
            subject_user_id="222",
            embedding=[1.0, 0.0, 0.0],
            embedding_model="fake-3",
        )
        shared = await self.store.add_memory(
            scope=self.scope,
            content="群共享：喜欢乌龙茶",
            subject_user_id=None,
            embedding=[1.0, 0.0, 0.0],
            embedding_model="fake-3",
        )

        vector_hits = await self.store.vector_search(
            self.scope,
            [1.0, 0.0, 0.0],
            limit=10,
            embedding_model="fake-3",
            subject_user_id="111",
        )
        vector_ids = {hit.memory.id for hit in vector_hits}
        self.assertIn(a.id, vector_ids)
        self.assertIn(shared.id, vector_ids)
        self.assertNotIn(b.id, vector_ids)

        keyword_hits = await self.store.keyword_search(
            self.scope,
            ["喜欢", "乌龙茶"],
            limit=10,
            subject_user_id="111",
        )
        keyword_ids = {hit.memory.id for hit in keyword_hits}
        self.assertIn(a.id, keyword_ids)
        self.assertIn(shared.id, keyword_ids)
        self.assertNotIn(b.id, keyword_ids)

        self.assertEqual(
            (await self.store.find_exact_memory(
                self.scope, a.content, subject_user_id="111"
            )).id,
            a.id,
        )
        self.assertIsNone(
            await self.store.find_exact_memory(
                self.scope, b.content, subject_user_id="111"
            )
        )

        retriever = HybridMemoryRetriever(
            self.store, MemorySettings(top_k=5, candidate_limit=10)
        )
        hybrid_hits = await retriever.retrieve(
            self.scope,
            "我喜欢喝什么？",
            query_embedding=[1.0, 0.0, 0.0],
            query_embedding_model="fake-3",
            subject_user_id="111",
        )
        hybrid_ids = {hit.memory.id for hit in hybrid_hits}
        self.assertIn(a.id, hybrid_ids)
        self.assertNotIn(b.id, hybrid_ids)


    async def test_week_old_memory_remains_retrievable(self) -> None:
        """测试用例：test_week_old_memory_remains_retrievable。"""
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
        """测试用例：test_hnsw_index_and_1024_vector_search。"""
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

    async def test_embedding_reindex_candidates_are_repository_scoped(self) -> None:
        stale = await self.store.add_memory(
            scope=self.scope,
            content="需要重建的向量",
            embedding=[1.0, 0.0, 0.0],
            embedding_model="old-model",
        )
        current = await self.store.add_memory(
            scope=self.scope,
            content="无需重建的向量",
            embedding=[0.0, 1.0, 0.0],
            embedding_model="current-model",
        )
        await self.store.add_memory(
            scope=self.other_scope,
            content="其他作用域",
            embedding=[1.0, 0.0, 0.0],
            embedding_model="old-model",
        )

        candidates = await self.store.list_embedding_reindex_candidates(
            scope=self.scope,
            embedding_model="current-model",
            embedding_dimension=3,
            force=False,
            limit=50,
        )

        self.assertEqual({item.id for item in candidates}, {stale.id})
        self.assertNotIn(current.id, {item.id for item in candidates})

if __name__ == "__main__":
    unittest.main()
