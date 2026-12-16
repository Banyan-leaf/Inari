#!/usr/bin/env python3
# Inari · Inari PostgreSQL 迁移执行器
# 文件：system/scripts/migrate.py
# 版本：随 Inari 仓库统一管理
# 依赖：asyncio, asyncpg, hashlib, pathlib, shared.db_settings, sys
# 联动：被 tests.integration.test_admin_repo, tests.integration.test_chat_flow, tests.integration.test_graph_flow, tests.integration.test_memory_admin 等 导入
# 层级：L4 — 辅助脚本
"""Inari PostgreSQL 迁移执行器。

规则：
- 按文件名排序执行 `system/sql/postgres/migrations/*.sql`；
- 每个文件在事务内执行，并在 `schema_migrations` 记录版本与 SHA256；
- 已执行文件若内容变化会直接失败，避免静默漂移。
"""

from __future__ import annotations

import asyncio
import hashlib
import sys
from pathlib import Path

import asyncpg

SYSTEM_ROOT = Path(__file__).resolve().parents[1]
if str(SYSTEM_ROOT) not in sys.path:
    sys.path.insert(0, str(SYSTEM_ROOT))

from shared.db_settings import PostgresSettings  # noqa: E402

MIGRATIONS_DIR = SYSTEM_ROOT / "sql" / "postgres" / "migrations"


# ============================================================================
# 1. 主要实现
# ============================================================================
async def _ensure_migrations_table(conn: asyncpg.Connection) -> None:
    """_ensure_migrations_table：Inari PostgreSQL 迁移执行器的内部辅助操作。

    Args:
        conn: 参数。（asyncpg.Connection）

    Returns:
        None。
    """
    await conn.execute(
        """
        CREATE TABLE IF NOT EXISTS schema_migrations (
            version TEXT PRIMARY KEY,
            checksum TEXT NOT NULL,
            applied_at TIMESTAMPTZ NOT NULL DEFAULT now()
        )
        """
    )


async def apply_migrations(conn: asyncpg.Connection, *, verbose: bool = True) -> list[str]:
    """应用未执行的迁移，返回本次执行的版本列表。"""

    await _ensure_migrations_table(conn)
    rows = await conn.fetch("SELECT version, checksum FROM schema_migrations")
    applied = {row["version"]: row["checksum"] for row in rows}

    files = sorted(MIGRATIONS_DIR.glob("*.sql"))
    if not files:
        raise RuntimeError(f"no migrations found in {MIGRATIONS_DIR}")

    executed: list[str] = []
    for path in files:
        version = path.stem
        sql = path.read_text(encoding="utf-8")
        checksum = hashlib.sha256(sql.encode("utf-8")).hexdigest()

        if version in applied:
            if applied[version] != checksum:
                raise RuntimeError(
                    f"migration {version} was modified after being applied"
                )
            continue

        async with conn.transaction():
            await conn.execute(sql)
            await conn.execute(
                "INSERT INTO schema_migrations (version, checksum) VALUES ($1, $2)",
                version,
                checksum,
            )
        executed.append(version)
        if verbose:
            print(f"applied {version} ({len(sql.encode('utf-8'))} bytes)")

    if verbose and not executed:
        print("schema up to date")
    return executed


async def main() -> int:
    """main：实现Inari PostgreSQL 迁移执行器对应逻辑。

    Returns:
        int。
    """
    settings = PostgresSettings.from_env()
    conn = await asyncpg.connect(**settings.connect_kwargs())
    try:
        await apply_migrations(conn)
    finally:
        await conn.close()
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
