#!/usr/bin/env python3
# Inari · test_profile_postgres
# 文件：system/tests/integration/test_profile_postgres.py
# 版本：随 Inari 仓库统一管理
# 依赖：adapters.driven.persistence.postgres_profiles, asyncpg, scripts.migrate, shared.db_settings, unittest, uuid
# 联动：无直接导入方
# 层级：Test — 单元/集成测试

"""测试模块：system/tests/integration/test_profile_postgres.py。"""
from __future__ import annotations

import unittest
from uuid import uuid4

import asyncpg

from adapters.driven.persistence.postgres_profiles import PostgresProfileRepository
from scripts.migrate import apply_migrations
from shared.db_settings import PostgresSettings


# ============================================================================
# 1. 主要实现
# ============================================================================
class ProfilePostgresIntegrationTest(unittest.IsolatedAsyncioTestCase):
    """ProfilePostgresIntegrationTest：测试用例集合。"""
    async def asyncSetUp(self) -> None:
        """asyncSetUp：实现test_profile_postgres对应逻辑。

        Returns:
            None。
        """
        settings = PostgresSettings.from_env()
        self.pool = await asyncpg.create_pool(**settings.connect_kwargs(), min_size=1, max_size=2)
        async with self.pool.acquire() as conn:
            await apply_migrations(conn, verbose=False)
        self.repo = PostgresProfileRepository(self.pool)
        self.user_id = f"u-{uuid4()}"
        self.group_id = f"g-{uuid4()}"

    async def asyncTearDown(self) -> None:
        """asyncTearDown：实现test_profile_postgres对应逻辑。

        Returns:
            None。
        """
        async with self.pool.acquire() as conn:
            await conn.execute(
                "DELETE FROM user_profiles WHERE user_id = $1", self.user_id
            )
            await conn.execute(
                "DELETE FROM group_member_profiles WHERE user_id = $1", self.user_id
            )
        await self.pool.close()

    async def test_profile_upsert_get_and_group_card_clear(self) -> None:
        """测试用例：test_profile_upsert_get_and_group_card_clear。"""
        await self.repo.upsert_user_profile(
            platform="qq", user_id=self.user_id, nickname="QQ昵称"
        )
        await self.repo.upsert_group_member(
            group_id=self.group_id,
            user_id=self.user_id,
            card="群名片",
            nickname="QQ昵称",
        )
        profile = await self.repo.get_user_profile("qq", self.user_id)
        member = await self.repo.get_group_member(self.group_id, self.user_id)
        self.assertEqual(profile.nickname, "QQ昵称")
        self.assertEqual(member.card, "群名片")
        self.assertEqual(member.nickname, "QQ昵称")

        await self.repo.upsert_group_member(
            group_id=self.group_id,
            user_id=self.user_id,
            card=None,
            nickname=None,
        )
        cleared = await self.repo.get_group_member(self.group_id, self.user_id)
        self.assertIsNone(cleared.card)
        self.assertEqual(cleared.nickname, "QQ昵称")


if __name__ == "__main__":
    unittest.main()
