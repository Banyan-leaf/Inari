#!/usr/bin/env python3
# Inari · Neo4j 图记忆投影：只从 PG 真相源同步，不承载一等业务状态
# 文件：system/adapters/driven/graph/neo4j_graph.py
# 版本：随 Inari 仓库统一管理
# 依赖：neo4j, ports.graph, ports.memory, shared.neo4j_settings, typing, uuid
# 联动：被 composition.runtime, scripts.backfill_graph, scripts.rebuild_graph_projection, tests.integration.test_graph_flow 导入
# 层级：Adapter — Driven / graph
"""Neo4j 图记忆投影：只从 PG 真相源同步，不承载一等业务状态。"""

from __future__ import annotations

from typing import Any, LiteralString, Sequence, cast
from uuid import UUID

from neo4j import AsyncDriver, AsyncGraphDatabase, AsyncSession

from ports.graph import GraphEntity, GraphRelation, GraphTriple
from ports.memory import MemoryScope
from shared.neo4j_settings import Neo4jSettings


# ============================================================================
# 1. 主要实现
# ============================================================================
class Neo4jGraphStore:
    """Neo4jGraphStore：Neo4j 图记忆投影：只从 PG 真相源同步，不承载一等业务状态。"""
    def __init__(self, settings: Neo4jSettings) -> None:
        """初始化实例。"""
        self._driver: AsyncDriver = AsyncGraphDatabase.driver(
            settings.uri,
            auth=(settings.user, settings.password),
            max_connection_pool_size=10,
        )

    async def _run(
        self, session: AsyncSession, query: LiteralString, **params: Any
    ) -> None:
        """_run：Neo4j 图记忆投影：只从 PG 真相源同步，不承载一等业务状态的内部辅助操作。

        Args:
            session: 参数。（AsyncSession）
            query: 参数。（str）
            params: 可变关键字参数。

        Returns:
            None。
        """
        result = await session.run(query, **params)
        await result.consume()

    async def ping(self) -> None:
        """ping：实现Neo4j 图记忆投影：只从 PG 真相源同步，不承载一等业务状态对应逻辑。

        Returns:
            None。
        """
        await self._driver.verify_connectivity()

    async def ensure_schema(self) -> None:
        """ensure_schema：实现Neo4j 图记忆投影：只从 PG 真相源同步，不承载一等业务状态对应逻辑。

        Returns:
            None。
        """
        await self._driver.verify_connectivity()
        queries: tuple[LiteralString, ...] = (
            "CREATE CONSTRAINT entity_id_unique IF NOT EXISTS "
            "FOR (e:Entity) REQUIRE e.id IS UNIQUE",
            "CREATE CONSTRAINT memory_id_unique IF NOT EXISTS "
            "FOR (m:Memory) REQUIRE m.id IS UNIQUE",
            "CREATE INDEX entity_scope_name IF NOT EXISTS "
            "FOR (e:Entity) ON (e.scope, e.name)",
            "CREATE INDEX entity_scope_type IF NOT EXISTS "
            "FOR (e:Entity) ON (e.scope, e.entity_type)",
            "CREATE INDEX entity_user_id IF NOT EXISTS "
            "FOR (e:Entity) ON (e.user_id)",
            "CREATE INDEX memory_scope IF NOT EXISTS "
            "FOR (m:Memory) ON (m.scope)",
        )
        async with self._driver.session() as session:
            for query in queries:
                await self._run(session, query)

    async def sync_memory(
        self,
        *,
        scope: MemoryScope,
        memory_id: UUID,
        memory_active: bool,
        entities: Sequence[GraphEntity],
        relations: Sequence[GraphRelation],
        about_entity_ids: Sequence[UUID],
    ) -> None:
        """sync_memory：实现Neo4j 图记忆投影：只从 PG 真相源同步，不承载一等业务状态对应逻辑。

        Args:
            scope: 记忆作用域。（MemoryScope）
            memory_id: 参数。（UUID）
            memory_active: 参数。（bool）
            entities: 参数。（Sequence[GraphEntity]）
            relations: 参数。（Sequence[GraphRelation]）
            about_entity_ids: 参数。（Sequence[UUID]）

        Returns:
            None。
        """
        scope_key = str(scope)
        scope_params = {
            "scope": scope_key,
            "scope_type": scope.type,
            "scope_id": scope.id,
        }
        async with self._driver.session() as session:
            # Memory 节点与 ABOUT 边重建；关系按证据状态逐条更新/删除。
            await self._run(
                session,
                "MATCH (m:Memory {id: $memory_id}) DETACH DELETE m",
                memory_id=str(memory_id),
            )
            for entity in entities:
                await self._run(
                    session,
                    """
                    MERGE (e:Entity {id: $id})
                    SET e += $properties
                    SET e.scope = $scope,
                        e.scope_type = $scope_type,
                        e.scope_id = $scope_id,
                        e.name = $name,
                        e.entity_type = $entity_type,
                        e.aliases = $aliases,
                        e.confidence = $confidence,
                        e.is_active = true,
                        e.subject_user_id = $subject_user_id,
                        e.updated_at = timestamp()
                    """,
                    id=str(entity.id),
                    properties=dict(entity.properties),
                    subject_user_id=entity.subject_user_id,
                    name=entity.name,
                    entity_type=entity.entity_type,
                    aliases=list(entity.aliases),
                    confidence=entity.confidence,
                    **scope_params,
                )
            if memory_active:
                await self._run(
                    session,
                    """
                    MERGE (m:Memory {id: $memory_id})
                    SET m.scope = $scope,
                        m.scope_type = $scope_type,
                        m.scope_id = $scope_id,
                        m.is_active = true,
                        m.updated_at = timestamp()
                    """,
                    memory_id=str(memory_id),
                    **scope_params,
                )
                if about_entity_ids:
                    await self._run(
                        session,
                        """
                        MATCH (m:Memory {id: $memory_id})
                        UNWIND $entity_ids AS entity_id
                        MATCH (e:Entity {id: entity_id, scope: $scope})
                        MERGE (m)-[:ABOUT]->(e)
                        """,
                        memory_id=str(memory_id),
                        entity_ids=[str(entity_id) for entity_id in about_entity_ids],
                        scope=scope_key,
                    )
            for relation in relations:
                if not relation.is_active:
                    await self._run(
                        session,
                        """
                        MATCH (s:Entity)-[r:REL {id: $relation_id}]->(t:Entity)
                        WHERE s.scope = $scope AND t.scope = $scope
                        DELETE r
                        """,
                        relation_id=str(relation.id),
                        scope=scope_key,
                    )
                    continue
                await self._run(
                    session,
                    """
                    MATCH (s:Entity {id: $source_id, scope: $scope}),
                          (t:Entity {id: $target_id, scope: $scope})
                    MERGE (s)-[r:REL {id: $relation_id}]->(t)
                    SET r.type = $relation_type,
                        r.relation_type = $relation_type,
                        r.confidence = $confidence,
                        r.source_memory_id = $source_memory_id,
                        r.scope = $scope,
                        r.valid_from = $valid_from,
                        r.valid_to = $valid_to,
                        r.subject_user_id = $subject_user_id,
                        r.updated_at = timestamp()
                    """,
                    subject_user_id=relation.subject_user_id,
                    source_id=str(relation.source_entity_id),
                    target_id=str(relation.target_entity_id),
                    relation_id=str(relation.id),
                    relation_type=relation.relation_type,
                    confidence=relation.confidence,
                    source_memory_id=(
                        str(relation.source_memory_id)
                        if relation.source_memory_id is not None
                        else None
                    ),
                    scope=scope_key,
                    valid_from=relation.valid_from.isoformat(),
                    valid_to=(
                        relation.valid_to.isoformat() if relation.valid_to else None
                    ),
                )

    async def query_neighbors(
        self,
        scope: MemoryScope,
        seed_entity_ids: Sequence[UUID],
        max_hops: int = 2,
        max_edges: int = 15,
        *,
        subject_user_id: str | None = None,
        include_shared: bool = True,
    ) -> list[GraphTriple]:
        """query_neighbors：实现Neo4j 图记忆投影：只从 PG 真相源同步，不承载一等业务状态对应逻辑。

        Args:
            scope: 记忆作用域。（MemoryScope）
            seed_entity_ids: 参数。（Sequence[UUID]）
            max_hops: 参数。（int）
            max_edges: 参数。（int）
            subject_user_id: 参数。（str | None）
            include_shared: 参数。（bool）

        Returns:
            list[GraphTriple]。
        """
        if not seed_entity_ids or max_edges <= 0:
            return []
        if max_hops not in (1, 2):
            raise ValueError("max_hops must be 1 or 2")
        scope_key = str(scope)
        query = f"""
            MATCH (seed:Entity {{scope: $scope}})
            WHERE seed.id IN $seed_ids
              AND (
                  $subject_user_id IS NULL
                  OR seed.subject_user_id = $subject_user_id
                  OR ($include_shared AND seed.subject_user_id IS NULL)
              )
            MATCH path = (seed)-[:REL*1..{max_hops}]-(:Entity {{scope: $scope}})
            UNWIND relationships(path) AS rel
            WITH DISTINCT rel, startNode(rel) AS s, endNode(rel) AS t
            WHERE s.scope = $scope AND t.scope = $scope
              AND (
                  $subject_user_id IS NULL
                  OR s.subject_user_id = $subject_user_id
                  OR ($include_shared AND s.subject_user_id IS NULL)
              )
              AND (
                  $subject_user_id IS NULL
                  OR t.subject_user_id = $subject_user_id
                  OR ($include_shared AND t.subject_user_id IS NULL)
              )
              AND (
                  $subject_user_id IS NULL
                  OR rel.subject_user_id = $subject_user_id
                  OR ($include_shared AND rel.subject_user_id IS NULL)
              )
            RETURN s.id AS source_id,
                   s.name AS source_name,
                   s.entity_type AS source_type,
                   rel.relation_type AS relation_type,
                   t.id AS target_id,
                   t.name AS target_name,
                   t.entity_type AS target_type,
                   rel.confidence AS confidence,
                   rel.id AS relation_id
            LIMIT $max_edges
        """
        async with self._driver.session() as session:
            result = await session.run(
                cast(LiteralString, query),
                scope=scope_key,
                seed_ids=[str(entity_id) for entity_id in seed_entity_ids],
                max_edges=max_edges,
                subject_user_id=subject_user_id,
                include_shared=include_shared,
            )
            rows = await result.data()
        triples: list[GraphTriple] = []
        for row in rows:
            triples.append(
                GraphTriple(
                    source_id=UUID(str(row["source_id"])),
                    source_name=str(row["source_name"]),
                    source_type=str(row["source_type"]),
                    relation_type=str(row["relation_type"]),
                    target_id=UUID(str(row["target_id"])),
                    target_name=str(row["target_name"]),
                    target_type=str(row["target_type"]),
                    confidence=float(row["confidence"] or 0.0),
                    relation_id=(
                        UUID(str(row["relation_id"]))
                        if row.get("relation_id")
                        else None
                    ),
                )
            )
        return triples

    async def delete_scope(self, scope: MemoryScope) -> None:
        """运维/测试清理一个 scope 的全部图节点与关系。"""

        async with self._driver.session() as session:
            await self._run(
                session,
                "MATCH (n) WHERE n.scope = $scope DETACH DELETE n",
                scope=str(scope),
            )

    async def close(self) -> None:
        """close：实现Neo4j 图记忆投影：只从 PG 真相源同步，不承载一等业务状态对应逻辑。

        Returns:
            None。
        """
        await self._driver.close()
