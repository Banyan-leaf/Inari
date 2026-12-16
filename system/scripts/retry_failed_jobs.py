#!/usr/bin/env python3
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


async def main() -> int:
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
