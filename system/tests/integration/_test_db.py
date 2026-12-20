"""Dedicated PostgreSQL database for integration tests.

Production workers continuously poll the operational database. Integration tests
therefore create their own database instead of enqueueing jobs beside a live
runtime.
"""

from __future__ import annotations

from dataclasses import replace
import os
import re

import asyncpg

from shared.db_settings import PostgresSettings

_DATABASE_NAME_RE = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


def resolve_test_database_name(configured_database: str) -> str:
    """Resolve the isolated database while rejecting an accidental production target."""

    test_database = os.getenv("TEST_POSTGRES_DB", "inari_test").strip()
    if not _DATABASE_NAME_RE.fullmatch(test_database):
        raise RuntimeError("TEST_POSTGRES_DB must be a simple PostgreSQL identifier")
    if test_database == configured_database and not test_database.endswith("_test"):
        raise RuntimeError(
            "integration tests must not use the production PostgreSQL database; "
            "set TEST_POSTGRES_DB to a separate database"
        )
    return test_database


async def _ensure_database(settings: PostgresSettings, database: str) -> None:
    connection = await asyncpg.connect(
        **replace(settings, database="postgres").connect_kwargs()
    )
    try:
        exists = await connection.fetchval(
            "SELECT 1 FROM pg_database WHERE datname = $1",
            database,
        )
        if exists:
            return
        try:
            await connection.execute(f'CREATE DATABASE "{database}"')
        except asyncpg.DuplicateDatabaseError:
            # Another test process may have created the same database first.
            return
    finally:
        await connection.close()


async def create_test_pool(*, min_size: int = 1, max_size: int = 2) -> asyncpg.Pool:
    """Create the test-only database on demand and connect a small asyncpg pool."""

    settings = PostgresSettings.from_env()
    database = resolve_test_database_name(settings.database)
    await _ensure_database(settings, database)
    return await asyncpg.create_pool(
        **replace(settings, database=database).connect_kwargs(),
        min_size=min_size,
        max_size=max_size,
    )
