#!/usr/bin/env python3
"""创建集成测试专用数据库（默认 inari_test），避免与生产 worker 共用任务队列。"""

from __future__ import annotations

import asyncio
import os
import re
import sys

import asyncpg

_DB_NAME_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


async def main() -> int:
    password = os.getenv("POSTGRES_PASSWORD", "")
    if not password:
        print("POSTGRES_PASSWORD is required", file=sys.stderr)
        return 1
    test_db = os.getenv("TEST_POSTGRES_DB", "inari_test").strip()
    if not _DB_NAME_RE.fullmatch(test_db):
        print("TEST_POSTGRES_DB must be a simple identifier", file=sys.stderr)
        return 1
    host = os.getenv("POSTGRES_HOST", "postgres")
    port = int(os.getenv("POSTGRES_PORT", "5432"))
    user = os.getenv("POSTGRES_USER", "inari")
    conn = await asyncpg.connect(
        host=host,
        port=port,
        user=user,
        password=password,
        database="postgres",
    )
    try:
        exists = await conn.fetchval(
            "SELECT 1 FROM pg_database WHERE datname = $1", test_db
        )
        if not exists:
            await conn.execute(f'CREATE DATABASE "{test_db}"')
            print(f"created test database: {test_db}")
        else:
            print(f"test database exists: {test_db}")
    finally:
        await conn.close()
    print(f"use POSTGRES_DB={test_db} for integration tests")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
