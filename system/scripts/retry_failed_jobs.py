#!/usr/bin/env python3
# Inari · 把达到最大重试次数的 failed turn_jobs 重置为 pending，交给运行中的 worker 重新处理
# 文件：system/scripts/retry_failed_jobs.py
# 版本：随 Inari 仓库统一管理
# 依赖：asyncio, asyncpg, pathlib, shared.db_settings, sys
# 联动：无直接导入方
# 层级：L4 — 辅助脚本
"""把达到最大重试次数的 failed turn_jobs 重置为 pending，交给运行中的 worker 重新处理。"""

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
async def main() -> int:
    """main：实现把达到最大重试次数的 failed turn_jobs 重置为 pending，交给运行中的 worker 重新处理对应逻辑。

    Returns:
        int。
    """
    settings = PostgresSettings.from_env()
    conn = await asyncpg.connect(**settings.connect_kwargs())
    try:
        status = await conn.execute(
            """
            UPDATE turn_jobs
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
    try:
        count = int(status.rsplit(" ", 1)[-1])
    except (ValueError, IndexError):
        count = 0
    print(f"requeued failed turn jobs: {count}")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
