#!/usr/bin/env python3
# Inari · test_graph_flow
# 文件：system/tests/integration/test_graph_flow.py
# 版本：随 Inari 仓库统一管理
# 依赖：adapters.driven.graph.neo4j_graph, adapters.driven.persistence.postgres_graph, adapters.driven.persistence.postgres_memory, asyncio, asyncpg, core.context.graph_builder, dataclasses, ports.graph 等
# 联动：无直接导入方
# 层级：Test — 单元/集成测试

"""测试模块：system/tests/integration/test_graph_flow.py。"""
from __future__ import annotations

import asyncio
import unittest
from dataclasses import replace
from uuid import UUID, uuid4

import asyncpg

from adapters.driven.graph.neo4j_graph import Neo4jGraphStore
from adapters.driven.persistence.postgres_graph import PostgresGraphRepository
from adapters.driven.persistence.postgres_memory import PostgresMemoryStore
from core.context.graph_builder import GraphContextBuilder
from ports.graph import GraphEntity, GraphRelation, GraphTriple
from ports.memory import MemoryScope
from scripts.migrate import apply_migrations
from shared.db_settings import PostgresSettings
from shared.graph_settings import GraphSettings
from shared.neo4j_settings import Neo4jSettings
from units.GraphUnit.extraction import (
    GraphExtractionResult,
    RawGraphEntity,
    RawGraphRelation,
)
from units.GraphUnit.service import GraphService


# ============================================================================
# 1. 主要实现
# ============================================================================
class MappingGraphExtractor:
    """MappingGraphExtractor：test_graph_flow。"""
    def __init__(self, results: dict[UUID, GraphExtractionResult]) -> None:
        """初始化实例。"""
        self.results = results
        self.calls: list[UUID] = []

    async def extract(self, memories):
        """extract：实现test_graph_flow对应逻辑。

        Args:
            memories: 参数。
        """
        memory = memories[0]
        self.calls.append(memory.id)
        return self.results[memory.id]


class FlakyExtractor(MappingGraphExtractor):
    """FlakyExtractor：test_graph_flow。"""
    def __init__(self, results: dict[UUID, GraphExtractionResult]) -> None:
        """初始化实例。"""
        super().__init__(results)
        self.fail_once = True
        self.attempts = 0

    async def extract(self, memories):
        """extract：实现test_graph_flow对应逻辑。

        Args:
            memories: 参数。
        """
        self.attempts += 1
        if self.fail_once:
            self.fail_once = False
            raise RuntimeError("transient graph extraction failure")
        return self.results[memories[0].id]


class FlakyReadyStore:
    """FlakyReadyStore：test_graph_flow。"""
    def __init__(self, delegate: Neo4jGraphStore) -> None:
        """初始化实例。"""
        self.delegate = delegate
        self.fail_once = True

    async def ensure_schema(self) -> None:
        """ensure_schema：实现test_graph_flow对应逻辑。

        Returns:
            None。
        """
        if self.fail_once:
            self.fail_once = False
            raise RuntimeError("neo4j initially unavailable")
        await self.delegate.ensure_schema()

    async def ping(self) -> None:
        """ping：实现test_graph_flow对应逻辑。

        Returns:
            None。
        """
        await self.delegate.ping()

    async def sync_memory(self, **kwargs) -> None:
        """sync_memory：实现test_graph_flow对应逻辑。

        Args:
            kwargs: 可变关键字参数。

        Returns:
            None。
        """
        await self.delegate.sync_memory(**kwargs)

    async def query_neighbors(
        self,
        scope: MemoryScope,
        seed_entity_ids,
        max_hops: int = 2,
        max_edges: int = 15,
        *,
        subject_user_id: str | None = None,
        include_shared: bool = True,
    ) -> list[GraphTriple]:
        """query_neighbors：实现test_graph_flow对应逻辑。

        Args:
            scope: 记忆作用域。（MemoryScope）
            seed_entity_ids: 参数。
            max_hops: 参数。（int）
            max_edges: 参数。（int）
            subject_user_id: 参数。（str | None）
            include_shared: 参数。（bool）

        Returns:
            list[GraphTriple]。
        """
        return await self.delegate.query_neighbors(
            scope,
            seed_entity_ids,
            max_hops=max_hops,
            max_edges=max_edges,
            subject_user_id=subject_user_id,
            include_shared=include_shared,
        )

    async def close(self) -> None:
        """close：实现test_graph_flow对应逻辑。

        Returns:
            None。
        """
        return None


class FlakyGraphStore:
    """FlakyGraphStore：test_graph_flow。"""
    def __init__(self, delegate: Neo4jGraphStore) -> None:
        """初始化实例。"""
        self.delegate = delegate
        self.sync_calls = 0
        self.sync_calls_by_memory = {}
        self.fail_once = True

    async def ensure_schema(self) -> None:
        """ensure_schema：实现test_graph_flow对应逻辑。

        Returns:
            None。
        """
        await self.delegate.ensure_schema()

    async def ping(self) -> None:
        """ping：实现test_graph_flow对应逻辑。

        Returns:
            None。
        """
        await self.delegate.ping()

    async def sync_memory(self, **kwargs) -> None:
        """sync_memory：实现test_graph_flow对应逻辑。

        Args:
            kwargs: 可变关键字参数。

        Returns:
            None。
        """
        self.sync_calls += 1
        memory_id = kwargs.get("memory_id")
        self.sync_calls_by_memory[memory_id] = (
            self.sync_calls_by_memory.get(memory_id, 0) + 1
        )
        if self.fail_once:
            self.fail_once = False
            raise RuntimeError("transient neo4j failure")
        await self.delegate.sync_memory(**kwargs)

    async def query_neighbors(
        self,
        scope: MemoryScope,
        seed_entity_ids,
        max_hops: int = 2,
        max_edges: int = 15,
        *,
        subject_user_id: str | None = None,
        include_shared: bool = True,
    ) -> list[GraphTriple]:
        """query_neighbors：实现test_graph_flow对应逻辑。

        Args:
            scope: 记忆作用域。（MemoryScope）
            seed_entity_ids: 参数。
            max_hops: 参数。（int）
            max_edges: 参数。（int）
            subject_user_id: 参数。（str | None）
            include_shared: 参数。（bool）

        Returns:
            list[GraphTriple]。
        """
        return await self.delegate.query_neighbors(
            scope,
            seed_entity_ids,
            max_hops=max_hops,
            max_edges=max_edges,
            subject_user_id=subject_user_id,
            include_shared=include_shared,
        )

    async def close(self) -> None:
        """close：实现test_graph_flow对应逻辑。

        Returns:
            None。
        """
        return None


def _extraction(
    memory_id: UUID,
    *,
    coffee_name: str = "美式咖啡",
    coffee_aliases: tuple[str, ...] = ("美式",),
    relation_confidence: float = 0.92,
) -> GraphExtractionResult:
    """_extraction：test_graph_flow的内部辅助操作。

    Args:
        memory_id: 参数。（UUID）
        coffee_name: 参数。（str）
        coffee_aliases: 参数。（tuple[str, ...]）
        relation_confidence: 参数。（float）

    Returns:
        GraphExtractionResult。
    """
    return GraphExtractionResult(
        entities=(
            RawGraphEntity(
                key="user",
                name="用户",
                entity_type="Person",
                aliases=("用户", "我"),
                confidence=0.95,
            ),
            RawGraphEntity(
                key="coffee",
                name=coffee_name,
                entity_type="Topic",
                aliases=coffee_aliases,
                confidence=0.9,
            ),
        ),
        relations=(
            RawGraphRelation(
                source_key="user",
                relation_type="PREFERS",
                target_key="coffee",
                confidence=relation_confidence,
                memory_id=memory_id,
            ),
        ),
    )


class GraphFlowIntegrationTest(unittest.IsolatedAsyncioTestCase):
    """GraphFlowIntegrationTest：测试用例集合。"""
    async def asyncSetUp(self) -> None:
        """asyncSetUp：实现test_graph_flow对应逻辑。

        Returns:
            None。
        """
        pg = PostgresSettings.from_env()
        self.pool = await asyncpg.create_pool(
            **pg.connect_kwargs(), min_size=1, max_size=2
        )
        async with self.pool.acquire() as conn:
            await apply_migrations(conn, verbose=False)
        self.store = PostgresMemoryStore(self.pool)
        self.settings = GraphSettings(
            max_hops=2,
            max_edges=15,
            max_seed_entities=5,
            query_timeout_seconds=3.0,
            outbox_max_attempts=3,
            outbox_retry_base_seconds=0,
            extract_max_attempts=3,
            extract_retry_base_seconds=0,
            reconnect_interval_seconds=3600.0,
        )
        self.repo = PostgresGraphRepository(
            self.pool, default_max_attempts=self.settings.outbox_max_attempts
        )
        neo4j_settings = Neo4jSettings.from_env()
        self.assertIsNotNone(neo4j_settings)
        assert neo4j_settings is not None
        self.neo4j = Neo4jGraphStore(neo4j_settings)
        await self.neo4j.ensure_schema()
        self.scope = MemoryScope("group", f"test-graph-{uuid4()}")
        self.other_scope = MemoryScope("group", f"test-graph-{uuid4()}")
        self.services: list[GraphService] = []

    async def asyncTearDown(self) -> None:
        """asyncTearDown：实现test_graph_flow对应逻辑。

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
        await self.neo4j.delete_scope(self.scope)
        await self.neo4j.delete_scope(self.other_scope)
        await self.neo4j.close()
        await self.pool.close()

    def _service(
        self,
        results: dict[UUID, GraphExtractionResult],
        graph_store=None,
    ) -> GraphService:
        """_service：test_graph_flow的内部辅助操作。

        Args:
            results: 参数。（dict[UUID, GraphExtractionResult]）
            graph_store: 参数。

        Returns:
            GraphService。
        """
        service = GraphService(
            repository=self.repo,
            graph_store=graph_store or self.neo4j,
            memory_store=self.store,
            extractor=MappingGraphExtractor(results),
            context_builder=GraphContextBuilder(),
            settings=self.settings,
        )
        self.services.append(service)
        return service

    async def test_graph_pg_to_neo4j_sync_and_cross_scope_isolation(self) -> None:
        """测试用例：test_graph_pg_to_neo4j_sync_and_cross_scope_isolation。"""
        memory = await self.store.add_memory(
            scope=self.scope,
            content="用户喜欢喝美式咖啡",
            subject_user_id="111",
        )
        other_memory = await self.store.add_memory(
            scope=self.other_scope,
            content="用户喜欢喝美式咖啡",
            subject_user_id="222",
        )
        service = self._service(
            {
                memory.id: _extraction(memory.id),
                other_memory.id: _extraction(other_memory.id),
            }
        )
        await service.enqueue_memories(
            scope=self.scope, user_id="111", memories=[memory]
        )
        await service.enqueue_memories(
            scope=self.other_scope, user_id="222", memories=[other_memory]
        )
        await service.wait_for_background_tasks(timeout=15)

        entities = await self.repo.list_entities(self.scope)
        names = {entity.name for entity in entities}
        self.assertIn("用户111", names)
        self.assertIn("美式咖啡", names)
        self.assertNotIn("用户222", names)
        other_names = {
            entity.name for entity in await self.repo.list_entities(self.other_scope)
        }
        self.assertIn("用户222", other_names)
        self.assertEqual(len(await self.repo.list_relations(self.scope)), 1)

        block = await service.retrieve_block(
            self.scope, "111", "我喜欢喝什么咖啡？", ["咖啡"]
        )
        self.assertIn("<graph_data", block)
        self.assertIn("PREFERS", block)
        self.assertIn("美式咖啡", block)
        self.assertIn("用户111", block)
        self.assertNotIn("用户222", block)

        other_block = await service.retrieve_block(
            self.other_scope, "222", "我喜欢喝什么咖啡？", ["咖啡"]
        )
        self.assertIn("用户222", other_block)
        self.assertNotIn("用户111", other_block)

        self.assertTrue(await self.store.deactivate_memory(self.scope, memory.id))
        self.assertEqual(await self.repo.list_relations(self.scope), [])
        await service.wait_for_background_tasks(timeout=15)
        self.assertEqual(
            await service.retrieve_block(
                self.scope, "111", "我喜欢喝什么咖啡？", ["咖啡"]
            ),
            "",
        )
        self.assertIn(
            "PREFERS",
            await service.retrieve_block(
                self.other_scope, "222", "我喜欢喝什么咖啡？", ["咖啡"]
            ),
        )

    async def test_shared_graph_subject_is_visible_to_all_group_members(self) -> None:
        """测试用例：test_shared_graph_subject_is_visible_to_all_group_members。"""
        shared_memory = await self.store.add_memory(
            scope=self.scope,
            content="群共享活动",
            subject_user_id=None,
        )
        extraction = GraphExtractionResult(
            entities=(
                RawGraphEntity(
                    key="activity",
                    name="群活动",
                    entity_type="Event",
                    aliases=("活动",),
                    confidence=0.9,
                ),
            ),
            relations=(
                RawGraphRelation(
                    source_key="activity",
                    relation_type="RELATES_TO",
                    target_key="activity",
                    confidence=0.9,
                    memory_id=shared_memory.id,
                ),
            ),
        )
        service = self._service({shared_memory.id: extraction})
        await service.enqueue_memories(
            scope=self.scope, user_id="111", memories=[shared_memory]
        )
        await service.wait_for_background_tasks(timeout=15)
        block_a = await service.retrieve_block(
            self.scope, "111", "群里有什么活动？", ["群活动"]
        )
        block_b = await service.retrieve_block(
            self.scope, "222", "群里有什么活动？", ["群活动"]
        )
        self.assertIn("群活动", block_a)
        self.assertIn("群活动", block_b)

    async def test_relation_evidence_survives_until_last_memory_invalidated(self) -> None:
        """测试用例：test_relation_evidence_survives_until_last_memory_invalidated。"""
        memory_a = await self.store.add_memory(
            scope=self.scope,
            content="用户喜欢喝美式咖啡",
            subject_user_id="111",
        )
        memory_b = await self.store.add_memory(
            scope=self.scope,
            content="用户很爱美式咖啡",
            subject_user_id="111",
        )
        service = self._service(
            {
                memory_a.id: _extraction(memory_a.id),
                memory_b.id: _extraction(memory_b.id),
            }
        )
        await service.enqueue_memories(
            scope=self.scope, user_id="111", memories=[memory_a, memory_b]
        )
        await service.wait_for_background_tasks(timeout=15)

        relations = await self.repo.list_relations(self.scope)
        self.assertEqual(len(relations), 1)
        evidence_count = await self.pool.fetchval(
            """
            SELECT count(*) FROM graph_relation_evidence e
            JOIN graph_relations r ON r.id = e.relation_id
            WHERE r.scope_type = $1 AND r.scope_id = $2
            """,
            self.scope.type,
            self.scope.id,
        )
        self.assertEqual(evidence_count, 2)

        self.assertTrue(await self.store.deactivate_memory(self.scope, memory_b.id))
        await service.wait_for_background_tasks(timeout=15)
        self.assertEqual(len(await self.repo.list_relations(self.scope)), 1)
        self.assertIn(
            "PREFERS",
            await service.retrieve_block(
                self.scope, "111", "我喜欢喝什么咖啡？", ["咖啡"]
            ),
        )

        self.assertTrue(await self.store.deactivate_memory(self.scope, memory_a.id))
        await service.wait_for_background_tasks(timeout=15)
        self.assertEqual(await self.repo.list_relations(self.scope), [])
        inactive = await self.repo.list_relations(
            self.scope, include_inactive=True
        )
        self.assertEqual(len(inactive), 1)
        self.assertFalse(inactive[0].is_active)
        self.assertEqual(
            await service.retrieve_block(
                self.scope, "111", "我喜欢喝什么咖啡？", ["咖啡"]
            ),
            "",
        )

    async def test_outbox_retry_and_processing_requeue_recovery(self) -> None:
        """测试用例：test_outbox_retry_and_processing_requeue_recovery。"""
        memory = await self.store.add_memory(
            scope=self.scope,
            content="用户喜欢喝美式咖啡",
            subject_user_id="111",
        )
        flaky = FlakyGraphStore(self.neo4j)
        service = self._service(
            {memory.id: _extraction(memory.id)}, graph_store=flaky
        )
        await service.enqueue_memories(
            scope=self.scope, user_id="111", memories=[memory]
        )
        await service.wait_for_background_tasks(timeout=15)

        self.assertEqual(flaky.sync_calls_by_memory.get(memory.id), 2)
        async with self.pool.acquire() as conn:
            row = await conn.fetchrow(
                "SELECT status, attempts FROM graph_outbox WHERE memory_id = $1",
                memory.id,
            )
            extract_row = await conn.fetchrow(
                "SELECT status, attempts FROM graph_extract_jobs WHERE memory_id = $1",
                memory.id,
            )
        self.assertEqual(row["status"], "done")
        self.assertEqual(row["attempts"], 1)
        self.assertEqual(extract_row["status"], "done")
        self.assertIn(
            "PREFERS",
            await service.retrieve_block(
                self.scope, "111", "我喜欢喝什么咖啡？", ["咖啡"]
            ),
        )

        async with self.pool.acquire() as conn:
            await conn.execute(
                "UPDATE graph_outbox SET status = 'processing' WHERE memory_id = $1",
                memory.id,
            )
        self.assertGreaterEqual(await self.repo.requeue_graph_outbox_processing(), 1)
        await service.wait_for_background_tasks(timeout=15)
        self.assertEqual(flaky.sync_calls_by_memory.get(memory.id), 3)

        async with self.pool.acquire() as conn:
            await conn.execute(
                "UPDATE graph_extract_jobs SET status = 'processing' WHERE memory_id = $1",
                memory.id,
            )
        self.assertGreaterEqual(await self.repo.requeue_graph_extract_processing(), 1)
        await service.wait_for_background_tasks(timeout=15)
        self.assertEqual(flaky.sync_calls_by_memory.get(memory.id), 4)
        async with self.pool.acquire() as conn:
            row = await conn.fetchrow(
                "SELECT status FROM graph_outbox WHERE memory_id = $1", memory.id
            )
            extract_row = await conn.fetchrow(
                "SELECT status FROM graph_extract_jobs WHERE memory_id = $1",
                memory.id,
            )
        self.assertEqual(row["status"], "done")
        self.assertEqual(extract_row["status"], "done")

    async def test_subject_separated_entities_and_user_identity_within_scope(self) -> None:
        """测试用例：test_subject_separated_entities_and_user_identity_within_scope。"""
        memory_a = await self.store.add_memory(
            scope=self.scope,
            content="用户喜欢喝美式咖啡",
            subject_user_id="111",
        )
        memory_b = await self.store.add_memory(
            scope=self.scope,
            content="用户也爱喝美式",
            subject_user_id="222",
        )
        service = self._service(
            {
                memory_a.id: _extraction(
                    memory_a.id, coffee_name="美式咖啡", coffee_aliases=("美式",)
                ),
                memory_b.id: _extraction(
                    memory_b.id, coffee_name="美式", coffee_aliases=()
                ),
            }
        )
        await service.enqueue_memories(
            scope=self.scope, user_id="111", memories=[memory_a]
        )
        await service.enqueue_memories(
            scope=self.scope, user_id="222", memories=[memory_b]
        )
        await service.wait_for_background_tasks(timeout=15)

        entities = await self.repo.list_entities(self.scope)
        names = [entity.name for entity in entities]
        self.assertIn("用户111", names)
        self.assertIn("用户222", names)
        self.assertIn("美式咖啡", names)
        self.assertIn("美式", names)
        self.assertEqual(len(await self.repo.list_relations(self.scope)), 2)
        self.assertEqual(
            {entity.subject_user_id for entity in entities}, {"111", "222"}
        )

        block = await service.retrieve_block(
            self.scope, "111", "我喝什么咖啡？", ["咖啡"]
        )
        self.assertIn("美式咖啡", block)
        self.assertNotIn("用户222", block)

        other_block = await service.retrieve_block(
            self.scope, "222", "我喝什么咖啡？", ["咖啡"]
        )
        self.assertIn("美式", other_block)
        self.assertNotIn("用户111", other_block)


    async def test_auto_reconnect_requeues_failed_outbox(self) -> None:
        """测试用例：test_auto_reconnect_requeues_failed_outbox。"""
        memory = await self.store.add_memory(
            scope=self.scope,
            content="用户喜欢喝美式咖啡",
            subject_user_id="111",
        )
        settings = replace(self.settings, reconnect_interval_seconds=0.05)
        flaky = FlakyReadyStore(self.neo4j)
        service = GraphService(
            repository=self.repo,
            graph_store=flaky,
            memory_store=self.store,
            extractor=MappingGraphExtractor(
                {memory.id: _extraction(memory.id)}
            ),
            context_builder=GraphContextBuilder(),
            settings=settings,
        )
        await service.enqueue_memories(
            scope=self.scope, user_id="111", memories=[memory]
        )
        self.assertEqual(await service.run_pending_extractions(limit=5), 1)
        self.assertEqual(await service.run_pending_outbox(limit=5), 0)
        async with self.pool.acquire() as conn:
            await conn.execute(
                """
                UPDATE graph_outbox
                SET status = 'failed', attempts = 3
                WHERE memory_id = $1
                """,
                memory.id,
            )
        await asyncio.sleep(0.06)
        self.assertGreaterEqual(await service.run_pending(limit=5), 1)
        async with self.pool.acquire() as conn:
            row = await conn.fetchrow(
                "SELECT status FROM graph_outbox WHERE memory_id = $1",
                memory.id,
            )
        self.assertEqual(row["status"], "done")
        self.assertIn(
            "PREFERS",
            await service.retrieve_block(
                self.scope, "111", "我喜欢喝什么咖啡？", ["咖啡"]
            ),
        )

    async def test_low_confidence_relation_requires_review_and_projects_after_approval(self) -> None:
        """测试用例：test_low_confidence_relation_requires_review_and_projects_after_approval。"""
        memory = await self.store.add_memory(
            scope=self.scope,
            content="用户喜欢喝美式咖啡",
            subject_user_id="111",
        )
        service = self._service(
            {memory.id: _extraction(memory.id, relation_confidence=0.2)}
        )
        await service.enqueue_memories(
            scope=self.scope, user_id="111", memories=[memory]
        )
        await service.wait_for_background_tasks(timeout=15)
        pending = await self.repo.list_pending_relations()
        matching = [item for item in pending if item["scope"] == str(self.scope)]
        self.assertEqual(len(matching), 1)
        block = await service.retrieve_block(
            self.scope, "111", "我喜欢喝什么咖啡？", ["咖啡"]
        )
        self.assertNotIn("PREFERS", block)
        self.assertTrue(
            await self.repo.review_relation(
                UUID(matching[0]["id"]), approve=True, reviewer="test-admin"
            )
        )
        await service.wait_for_background_tasks(timeout=15)
        block = await service.retrieve_block(
            self.scope, "111", "我喜欢喝什么咖啡？", ["咖啡"]
        )
        self.assertIn("PREFERS", block)
        self.assertIn("美式咖啡", block)
        self.assertIn("用户111", block)

    async def test_extraction_job_retries_independently(self) -> None:
        """测试用例：test_extraction_job_retries_independently。"""
        memory = await self.store.add_memory(
            scope=self.scope,
            content="用户喜欢喝美式咖啡",
            subject_user_id="111",
        )
        extractor = FlakyExtractor({memory.id: _extraction(memory.id)})
        service = GraphService(
            repository=self.repo,
            graph_store=self.neo4j,
            memory_store=self.store,
            extractor=extractor,
            context_builder=GraphContextBuilder(),
            settings=self.settings,
        )
        await service.enqueue_memories(
            scope=self.scope, user_id="111", memories=[memory]
        )
        await service.wait_for_background_tasks(timeout=15)

        self.assertEqual(extractor.attempts, 2)
        async with self.pool.acquire() as conn:
            extract_row = await conn.fetchrow(
                "SELECT status, attempts FROM graph_extract_jobs WHERE memory_id = $1",
                memory.id,
            )
            outbox_row = await conn.fetchrow(
                "SELECT status FROM graph_outbox WHERE memory_id = $1",
                memory.id,
            )
        self.assertEqual(extract_row["status"], "done")
        self.assertEqual(extract_row["attempts"], 1)
        self.assertEqual(outbox_row["status"], "done")
        self.assertIn(
            "PREFERS",
            await service.retrieve_block(
                self.scope, "111", "我喜欢喝什么咖啡？", ["咖啡"]
            ),
        )

if __name__ == "__main__":
    unittest.main()
