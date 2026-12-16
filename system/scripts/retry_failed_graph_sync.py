#!/usr/bin/env python3
# Inari · 把达到最大重试次数的 failed 图抽取任务和图 outbox 重置为 pending
# 文件：system/scripts/retry_failed_graph_sync.py
# 版本：随 Inari 仓库统一管理
# 依赖：asyncio, asyncpg, pathlib, shared.db_settings, sys
# 联动：无直接导入方
# 层级：L4 — 辅助脚本
"""把达到最大重试次数的 failed 图抽取任务和图 outbox 重置为 pending。"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

import asyncpg

SYSTEM_ROOT = Path(__file__).resolve().parents[1]
if str(SYSTEM_ROOT) not in sys.path:
    sys.path.insert(0, str(SYSTEM_ROOT))

from shared.db_settings import PostgresSettings  # noqa: E402


# ============================================================================
# 1. 主要实现
# ============================================================================
def _count(status: str) -> int:
    """_count：把达到最大重试次数的 failed 图抽取任务和图 outbox 重置为 pending的内部辅助操作。

    Args:
        status: 参数。（str）

    Returns:
        int。
    """
    try:
        return int(status.rsplit(" ", 1)[-1])
    except (ValueError, IndexError):
        return 0


async def main() -> int:
    """main：实现把达到最大重试次数的 failed 图抽取任务和图 outbox 重置为 pending对应逻辑。

    Returns:
        int。
    """
    conn = await asyncpg.connect(**PostgresSettings.from_env().connect_kwargs())
    try:
        outbox_status = await conn.execute(
            """
            UPDATE graph_outbox
            SET status = 'pending',
                attempts = 0,
                next_retry_at = now(),
                last_error = NULL,
                updated_at = now()
            WHERE status = 'failed'
            """
        )
        extract_status = await conn.execute(
            """
            UPDATE graph_extract_jobs
            SET status = 'pending',
                attempts = 0,
                next_retry_at = now(),
                last_error = NULL,
                updated_at = now()
            WHERE status = 'failed'
            """
        )
    finally:
        await conn.close()
    print(
        f"requeued failed graph outbox jobs: {_count(outbox_status)}; "
        f"graph extract jobs: {_count(extract_status)}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
