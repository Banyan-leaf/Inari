#!/usr/bin/env python3
# Inari · 按 PG 真相源重建 Neo4j 图投影
# 文件：system/scripts/rebuild_graph_projection.py
# 版本：随 Inari 仓库统一管理
# 依赖：adapters.driven.ai.deepseek, adapters.driven.graph.neo4j_graph, adapters.driven.persistence.postgres_graph, adapters.driven.persistence.postgres_memory, argparse, asyncio, asyncpg 等
# 联动：无直接导入方
# 层级：L4 — 辅助脚本
"""按 PG 真相源重建 Neo4j 图投影。

默认模式：清空目标 scope 的 Neo4j 投影，重置/重排 outbox，并为无 outbox 的
活跃记忆补入图抽取任务，然后 drain。
--re-extract：同时清空目标 scope 的 PG 图数据，对所有活跃记忆重新抽取图谱。
--dry-run：只统计不修改。
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

import asyncpg

SYSTEM_ROOT = Path(__file__).resolve().parents[1]
if str(SYSTEM_ROOT) not in sys.path:
    sys.path.insert(0, str(SYSTEM_ROOT))

from adapters.driven.ai.deepseek import DeepSeekClient  # noqa: E402
from adapters.driven.graph.neo4j_graph import Neo4jGraphStore  # noqa: E402
from adapters.driven.persistence.postgres_graph import PostgresGraphRepository  # noqa: E402
from adapters.driven.persistence.postgres_memory import PostgresMemoryStore  # noqa: E402
from core.context.graph_builder import GraphContextBuilder  # noqa: E402
from ports.memory import MemoryScope  # noqa: E402
from shared.db_settings import PostgresSettings  # noqa: E402
from shared.graph_settings import GraphSettings  # noqa: E402
from shared.llm_settings import DeepSeekSettings  # noqa: E402
from shared.neo4j_settings import Neo4jSettings  # noqa: E402
from shared.prompts import load_prompt  # noqa: E402
from units.GraphUnit.extraction import GraphExtractor  # noqa: E402
from units.GraphUnit.service import GraphService  # noqa: E402


# ============================================================================
# 1. 主要实现
# ============================================================================
def parse_args() -> argparse.Namespace:
    """parse_args：实现按 PG 真相源重建 Neo4j 图投影对应逻辑。

    Returns:
        argparse.Namespace。
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--scope-type", choices=("group", "private"))
    parser.add_argument("--scope-id")
    parser.add_argument("--re-extract", action="store_true")
    parser.add_argument("--dry-run", action="store_true")
    args = parser.parse_args()
    if bool(args.scope_type) != bool(args.scope_id):
        parser.error("--scope-type and --scope-id must be provided together")
    return args


async def target_scopes(pool: asyncpg.Pool, args: argparse.Namespace) -> list[MemoryScope]:
    """target_scopes：实现按 PG 真相源重建 Neo4j 图投影对应逻辑。

    Args:
        pool: 数据库连接池。（asyncpg.Pool）
        args: 参数。（argparse.Namespace）

    Returns:
        list[MemoryScope]。
    """
    if args.scope_type:
        return [MemoryScope(type=args.scope_type, id=args.scope_id)]
    rows = await pool.fetch(
        """
        SELECT DISTINCT scope_type, scope_id FROM (
            SELECT scope_type, scope_id FROM memories
            UNION SELECT scope_type, scope_id FROM graph_entities
            UNION SELECT scope_type, scope_id FROM graph_outbox
            UNION SELECT scope_type, scope_id FROM graph_extract_jobs
        ) s
        ORDER BY scope_type, scope_id
        """
    )
    return [MemoryScope(type=row["scope_type"], id=row["scope_id"]) for row in rows]


async def main() -> int:
    """main：实现按 PG 真相源重建 Neo4j 图投影对应逻辑。

    Returns:
        int。
    """
    args = parse_args()
    pg = PostgresSettings.from_env()
    pool = await asyncpg.create_pool(**pg.connect_kwargs(), min_size=1, max_size=2)
    try:
        scopes = await target_scopes(pool, args)
        if args.dry_run:
            active = 0
            outbox = 0
            entities = 0
            for scope in scopes:
                active += int(
                    await pool.fetchval(
                        "SELECT count(*) FROM memories WHERE scope_type=$1 AND scope_id=$2 AND is_active",
                        scope.type,
                        scope.id,
                    )
                )
                outbox += int(
                    await pool.fetchval(
                        "SELECT count(*) FROM graph_outbox WHERE scope_type=$1 AND scope_id=$2",
                        scope.type,
                        scope.id,
                    )
                )
                entities += int(
                    await pool.fetchval(
                        "SELECT count(*) FROM graph_entities WHERE scope_type=$1 AND scope_id=$2",
                        scope.type,
                        scope.id,
                    )
                )
            print(
                f"dry-run scopes={len(scopes)} active_memories={active} "
                f"outbox_rows={outbox} entities={entities} re_extract={args.re_extract}"
            )
            return 0

        ds = DeepSeekSettings.from_env()
        neo = Neo4jSettings.from_env()
        graph_settings = GraphSettings.from_env()
        if ds is None or neo is None:
            print("DEEPSEEK_* and NEO4J_* must be configured", file=sys.stderr)
            return 1
        store = PostgresMemoryStore(pool)
        repo = PostgresGraphRepository(
            pool, default_max_attempts=graph_settings.outbox_max_attempts
        )
        neo_store = Neo4jGraphStore(neo)
        llm = DeepSeekClient(ds)
        try:
            graph_service = GraphService(
                repository=repo,
                graph_store=neo_store,
                memory_store=store,
                extractor=GraphExtractor(llm, load_prompt("graph_extract.txt")),
                context_builder=GraphContextBuilder(),
                settings=graph_settings,
            )
            if not await graph_service.ensure_ready():
                print("Neo4j is unavailable; rebuild aborted", file=sys.stderr)
                return 1
            for scope in scopes:
                await neo_store.delete_scope(scope)
            if args.re_extract:
                async with pool.acquire() as conn:
                    for scope in scopes:
                        for table in (
                            "graph_outbox",
                            "graph_extract_jobs",
                            "graph_relations",
                            "graph_entities",
                        ):
                            await conn.execute(
                                f"DELETE FROM {table} WHERE scope_type=$1 AND scope_id=$2",
                                scope.type,
                                scope.id,
                            )
            else:
                async with pool.acquire() as conn:
                    for scope in scopes:
                        await conn.execute(
                            """
                            UPDATE graph_outbox
                            SET status = 'pending',
                                attempts = 0,
                                next_retry_at = now(),
                                last_error = NULL,
                                updated_at = now()
                            WHERE scope_type = $1 AND scope_id = $2
                            """,
                            scope.type,
                            scope.id,
                        )
                        await conn.execute(
                            """
                            UPDATE graph_extract_jobs
                            SET status = 'pending',
                                updated_at = now()
                            WHERE scope_type = $1 AND scope_id = $2
                              AND status = 'processing'
                            """,
                            scope.type,
                            scope.id,
                        )

            enqueued = 0
            for scope in scopes:
                rows = await pool.fetch(
                    """
                    SELECT DISTINCT subject_user_id
                    FROM memories
                    WHERE scope_type = $1 AND scope_id = $2 AND is_active
                    """,
                    scope.type,
                    scope.id,
                )
                for row in rows:
                    subject = row["subject_user_id"]
                    memory_rows = await pool.fetch(
                        """
                        SELECT id FROM memories
                        WHERE scope_type = $1
                          AND scope_id = $2
                          AND is_active
                          AND subject_user_id IS NOT DISTINCT FROM $3
                        ORDER BY created_at ASC
                        LIMIT 1000
                        """,
                        scope.type,
                        scope.id,
                        subject,
                    )
                    memories = []
                    for memory_row in memory_rows:
                        memory = await store.get_memory(scope, memory_row["id"])
                        if memory is not None:
                            memories.append(memory)
                    await graph_service.enqueue_memories(
                        scope=scope,
                        user_id=subject or f"scope-{scope.id}",
                        memories=memories,
                        request_id=None,
                    )
                    enqueued += len(memories)
            processed = await graph_service.wait_for_background_tasks()
            print(
                f"rebuild done scopes={len(scopes)} re_extract={args.re_extract} "
                f"enqueued={enqueued} worker_processed={processed}"
            )
        finally:
            await llm.aclose()
            await neo_store.close()
    finally:
        await pool.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
