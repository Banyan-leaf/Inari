#!/usr/bin/env python3
# Inari · 按当前 EMBEDDING_* 配置回填/重建 active 记忆的向量，并确保当前维度的 HNSW 索引存在
# 文件：system/scripts/reindex_embeddings.py
# 版本：随 Inari 仓库统一管理
# 依赖：adapters.driven.ai.openai_embedding, adapters.driven.persistence.postgres_memory, argparse, asyncio, asyncpg, pathlib, ports.memory, shared.db_settings, shared.embedding_settings, sys, uuid
# 联动：无直接导入方
# 层级：L4 — 辅助脚本
"""按当前 EMBEDDING_* 配置回填/重建 active 记忆的向量，并确保当前维度的 HNSW 索引存在。

用法示例（容器内）：
  python /app/system/scripts/reindex_embeddings.py --dry-run
  python /app/system/scripts/reindex_embeddings.py --force --batch-size 32
  python /app/system/scripts/reindex_embeddings.py --scope-type private --scope-id 123456
"""

from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path
from uuid import UUID

import asyncpg

SYSTEM_ROOT = Path(__file__).resolve().parents[1]
if str(SYSTEM_ROOT) not in sys.path:
    sys.path.insert(0, str(SYSTEM_ROOT))

from adapters.driven.ai.openai_embedding import OpenAIEmbeddingProvider  # noqa: E402
from adapters.driven.persistence.postgres_memory import PostgresMemoryStore  # noqa: E402
from ports.memory import MemoryScope  # noqa: E402
from shared.db_settings import PostgresSettings  # noqa: E402
from shared.embedding_settings import EmbeddingSettings  # noqa: E402


# ============================================================================
# 1. 主要实现
# ============================================================================
def parse_args() -> argparse.Namespace:
    """parse_args：实现按当前 EMBEDDING_* 配置回填/重建 active 记忆的向量，并确保当前维度的 HNSW 索引存在对应逻辑。

    Returns:
        argparse.Namespace。
    """
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--force", action="store_true", help="重新嵌入所有 active 记忆")
    parser.add_argument("--dry-run", action="store_true", help="只统计待处理数量，不调用模型")
    parser.add_argument("--batch-size", type=int, default=32)
    parser.add_argument("--scope-type", choices=("group", "private"))
    parser.add_argument("--scope-id")
    args = parser.parse_args()
    if bool(args.scope_type) != bool(args.scope_id):
        parser.error("--scope-type and --scope-id must be provided together")
    if args.batch_size < 1:
        parser.error("--batch-size must be positive")
    return args


def build_query(args: argparse.Namespace, last_id: UUID) -> tuple[str, list[object]]:
    """build_query：实现按当前 EMBEDDING_* 配置回填/重建 active 记忆的向量，并确保当前维度的 HNSW 索引存在对应逻辑。

    Args:
        args: 参数。（argparse.Namespace）
        last_id: 参数。（UUID）

    Returns:
        tuple[str, list[object]]。
    """
    conditions = ["is_active", "id > $1"]
    params: list[object] = [last_id]
    if not args.force:
        conditions.append(
            "("
            "embedding IS NULL OR embedding_model IS DISTINCT FROM $2 "
            "OR embedding_dim IS DISTINCT FROM $3"
            ")"
        )
        params.extend([args.model, args.dimension])
    if args.scope_type:
        conditions.append(f"scope_type = ${len(params) + 1}")
        params.append(args.scope_type)
        conditions.append(f"scope_id = ${len(params) + 1}")
        params.append(args.scope_id)
    limit_placeholder = f"${len(params) + 1}"
    params.append(args.batch_size)
    sql = (
        "SELECT id, scope_type, scope_id, content FROM memories "
        "WHERE " + " AND ".join(conditions) + " ORDER BY id ASC "
        f"LIMIT {limit_placeholder}"
    )
    return sql, params


async def ensure_index(pool: asyncpg.Pool, dimension: int) -> str:
    """ensure_index：实现按当前 EMBEDDING_* 配置回填/重建 active 记忆的向量，并确保当前维度的 HNSW 索引存在对应逻辑。

    Args:
        pool: 数据库连接池。（asyncpg.Pool）
        dimension: 参数。（int）

    Returns:
        str。
    """
    index_name = f"memories_embedding_{dimension}_hnsw_idx"
    async with pool.acquire() as conn:
        await conn.execute(
            f"""
            CREATE INDEX IF NOT EXISTS {index_name}
            ON memories USING hnsw ((embedding::vector({dimension})) vector_cosine_ops)
            WITH (m = 16, ef_construction = 64)
            WHERE is_active AND embedding IS NOT NULL AND embedding_dim = {dimension}
            """
        )
    return index_name


async def main() -> int:
    """main：实现按当前 EMBEDDING_* 配置回填/重建 active 记忆的向量，并确保当前维度的 HNSW 索引存在对应逻辑。

    Returns:
        int。
    """
    args = parse_args()
    pg = PostgresSettings.from_env()
    emb = EmbeddingSettings.from_env()
    if emb is None:
        print("EMBEDDING_* is not configured", file=sys.stderr)
        return 1
    args.model = emb.model
    args.dimension = emb.dimension

    pool = await asyncpg.create_pool(**pg.connect_kwargs(), min_size=1, max_size=2)
    store = PostgresMemoryStore(pool)
    embedder = OpenAIEmbeddingProvider(emb) if not args.dry_run else None
    scanned = 0
    updated = 0
    last_id = UUID(int=0)
    try:
        while True:
            sql, params = build_query(args, last_id)
            rows = await pool.fetch(sql, *params)
            if not rows:
                break
            scanned += len(rows)
            last_id = rows[-1]["id"]
            if args.dry_run:
                print(f"dry-run pending={scanned} last_id={last_id}")
                continue
            assert embedder is not None
            vectors = await embedder.embed([str(row["content"]) for row in rows])
            if len(vectors) != len(rows):
                raise RuntimeError("embedding count mismatch")
            for row, vector in zip(rows, vectors):
                scope = MemoryScope(type=row["scope_type"], id=row["scope_id"])
                if await store.update_memory_embedding(scope, row["id"], vector, emb.model):
                    updated += 1
            print(f"processed={scanned} updated={updated} last_id={last_id}")

        if args.dry_run:
            print(f"dry-run scanned={scanned} model={emb.model} dim={emb.dimension}")
        else:
            index_name = await ensure_index(pool, emb.dimension)
            print(
                f"done scanned={scanned} updated={updated} "
                f"model={emb.model} dim={emb.dimension} index={index_name}"
            )
    finally:
        if embedder is not None:
            await embedder.aclose()
        await pool.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
