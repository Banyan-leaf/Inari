#!/usr/bin/env python3
# Inari · 为已有活跃记忆补齐 M2 图谱（无 graph_outbox 的记忆）
# 文件：system/scripts/backfill_graph.py
# 版本：随 Inari 仓库统一管理
# 依赖：adapters.driven.ai.deepseek, adapters.driven.graph.neo4j_graph, adapters.driven.persistence.postgres_graph, adapters.driven.persistence.postgres_memory, argparse, asyncio, asyncpg 等
# 联动：无直接导入方
# 层级：L4 — 辅助脚本
"""为已有活跃记忆补齐 M2 图谱（无 graph_outbox 的记忆）。

默认会调用 utility 模型和 Neo4j；先运行 --dry-run 查看待补数量。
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
    """parse_args：实现为已有活跃记忆补齐 M2 图谱（无 graph_outbox 的记忆）对应逻辑。

    Returns:
        argparse.Namespace。
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dry-run", action="store_true")
    parser.add_argument("--batch-size", type=int, default=5)
    args = parser.parse_args()
    if args.batch_size < 1:
        parser.error("--batch-size must be positive")
    return args


async def missing_groups(pool: asyncpg.Pool) -> list[asyncpg.Record]:
    """missing_groups：实现为已有活跃记忆补齐 M2 图谱（无 graph_outbox 的记忆）对应逻辑。

    Args:
        pool: 数据库连接池。（asyncpg.Pool）

    Returns:
        list[asyncpg.Record]。
    """
    return await pool.fetch(
        """
        SELECT DISTINCT m.scope_type, m.scope_id, m.subject_user_id
        FROM memories m
        WHERE m.is_active
          AND NOT EXISTS (
              SELECT 1 FROM graph_outbox o WHERE o.memory_id = m.id
          )
        ORDER BY m.scope_type, m.scope_id, m.subject_user_id
        """
    )


async def main() -> int:
    """main：实现为已有活跃记忆补齐 M2 图谱（无 graph_outbox 的记忆）对应逻辑。

    Returns:
        int。
    """
    args = parse_args()
    pg = PostgresSettings.from_env()
    ds = DeepSeekSettings.from_env()
    neo = Neo4jSettings.from_env()
    graph_settings = GraphSettings.from_env()
    if ds is None or neo is None:
        print("DEEPSEEK_* and NEO4J_* must be configured", file=sys.stderr)
        return 1
    pool = await asyncpg.create_pool(**pg.connect_kwargs(), min_size=1, max_size=2)
    groups = await missing_groups(pool)
    if args.dry_run:
        count = await pool.fetchval(
            """
            SELECT count(*) FROM memories m
            WHERE m.is_active
              AND NOT EXISTS (
                  SELECT 1 FROM graph_outbox o WHERE o.memory_id = m.id
              )
            """
        )
        print(f"dry-run groups={len(groups)} memories={int(count)}")
        await pool.close()
        return 0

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
        processed = 0
        for group in groups:
            scope = MemoryScope(type=group["scope_type"], id=group["scope_id"])
            subject = group["subject_user_id"]
            rows = await pool.fetch(
                """
                SELECT id FROM memories
                WHERE scope_type = $1
                  AND scope_id = $2
                  AND is_active
                  AND subject_user_id IS NOT DISTINCT FROM $3
                ORDER BY created_at ASC
                LIMIT 500
                """,
                scope.type,
                scope.id,
                subject,
            )
            memories = []
            for row in rows:
                memory = await store.get_memory(scope, row["id"])
                if memory is not None:
                    memories.append(memory)
            pending_ids = set(
                await repo.memory_ids_without_outbox(
                    scope, [memory.id for memory in memories]
                )
            )
            pending = [memory for memory in memories if memory.id in pending_ids]
            for start in range(0, len(pending), args.batch_size):
                batch = pending[start : start + args.batch_size]
                await graph_service.enqueue_memories(
                    scope=scope,
                    user_id=subject or f"scope-{scope.id}",
                    memories=batch,
                    request_id=None,
                )
                processed += len(batch)
                print(
                    f"processed={processed} scope={scope} subject={subject} "
                    f"batch={len(batch)}"
                )
        worker_processed = await graph_service.wait_for_background_tasks()
        print(
            f"done enqueued={processed} worker_processed={worker_processed}"
        )
    finally:
        await llm.aclose()
        await neo_store.close()
        await pool.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
