#!/usr/bin/env python3
# Inari · PostgreSQL 用户档案仓储
# 文件：system/adapters/driven/persistence/postgres_profiles.py
# 版本：随 Inari 仓库统一管理
# 依赖：asyncpg, ports.profile
# 联动：被 composition.runtime, tests.integration.test_profile_postgres 导入
# 层级：Adapter — Driven / persistence
"""PostgreSQL 用户档案仓储。"""

from __future__ import annotations

import unicodedata

import asyncpg

from ports.profile import GroupMemberProfile, UserProfile


# ============================================================================
# 1. 主要实现
# ============================================================================
class PostgresProfileRepository:
    """PostgresProfileRepository：PostgreSQL 用户档案仓储。"""
    def __init__(self, pool: asyncpg.Pool) -> None:
        """初始化实例。"""
        self._pool = pool


    @staticmethod
    def _normalize_alias(alias: str | None) -> str:
        return " ".join(unicodedata.normalize("NFKC", str(alias or "")).casefold().split())

    async def _sync_alias(
        self, *, alias: str | None, user_id: str, source: str, confidence: float
    ) -> None:
        clean = " ".join(str(alias or "").split()).strip()
        normalized = self._normalize_alias(clean)
        if len(normalized) < 2 or normalized in {"用户", "我", "自己"}:
            return
        await self._pool.execute(
            """
            INSERT INTO user_aliases
                (alias, normalized_alias, subject_user_id, source, confidence)
            VALUES ($1, $2, $3, $4, $5)
            ON CONFLICT (normalized_alias, subject_user_id) DO UPDATE SET
                alias = EXCLUDED.alias,
                confidence = GREATEST(user_aliases.confidence, EXCLUDED.confidence),
                is_active = true,
                updated_at = now()
            """,
            clean,
            normalized,
            str(user_id),
            source,
            float(confidence),
        )

    async def upsert_user_profile(
        self, *, platform: str, user_id: str, nickname: str | None
    ) -> None:
        """upsert_user_profile：实现PostgreSQL 用户档案仓储对应逻辑。

        Args:
            platform: 参数。（str）
            user_id: QQ 用户 ID。（str）
            nickname: 参数。（str | None）

        Returns:
            None。
        """
        await self._pool.execute(
            """
            INSERT INTO user_profiles (platform, user_id, nickname, updated_at)
            VALUES ($1, $2, $3, now())
            ON CONFLICT (platform, user_id) DO UPDATE SET
                nickname = COALESCE(EXCLUDED.nickname, user_profiles.nickname),
                updated_at = now()
            """,
            platform,
            user_id,
            nickname,
        )
        await self._sync_alias(
            alias=nickname, user_id=user_id, source="qq_nickname", confidence=0.75
        )

    async def upsert_group_member(
        self,
        *,
        group_id: str,
        user_id: str,
        card: str | None,
        nickname: str | None,
    ) -> None:
        """upsert_group_member：实现PostgreSQL 用户档案仓储对应逻辑。

        Args:
            group_id: 参数。（str）
            user_id: QQ 用户 ID。（str）
            card: 参数。（str | None）
            nickname: 参数。（str | None）

        Returns:
            None。
        """
        await self._pool.execute(
            """
            INSERT INTO group_member_profiles (group_id, user_id, card, nickname, updated_at)
            VALUES ($1, $2, $3, $4, now())
            ON CONFLICT (group_id, user_id) DO UPDATE SET
                card = EXCLUDED.card,
                nickname = COALESCE(EXCLUDED.nickname, group_member_profiles.nickname),
                updated_at = now()
            """,
            group_id,
            user_id,
            card,
            nickname,
        )
        await self._sync_alias(
            alias=card, user_id=user_id, source="group_card", confidence=0.85
        )
        await self._sync_alias(
            alias=nickname, user_id=user_id, source="qq_nickname", confidence=0.75
        )

    async def get_user_profile(self, platform: str, user_id: str) -> UserProfile | None:
        """get_user_profile：实现PostgreSQL 用户档案仓储对应逻辑。

        Args:
            platform: 参数。（str）
            user_id: QQ 用户 ID。（str）

        Returns:
            UserProfile | None。
        """
        row = await self._pool.fetchrow(
            """
            SELECT platform, user_id, nickname
            FROM user_profiles
            WHERE platform = $1 AND user_id = $2
            """,
            platform,
            user_id,
        )
        if row is None:
            return None
        return UserProfile(
            platform=str(row["platform"]),
            user_id=str(row["user_id"]),
            nickname=row["nickname"],
        )

    async def get_group_member(
        self, group_id: str, user_id: str
    ) -> GroupMemberProfile | None:
        """get_group_member：实现PostgreSQL 用户档案仓储对应逻辑。

        Args:
            group_id: 参数。（str）
            user_id: QQ 用户 ID。（str）

        Returns:
            GroupMemberProfile | None。
        """
        row = await self._pool.fetchrow(
            """
            SELECT group_id, user_id, card, nickname
            FROM group_member_profiles
            WHERE group_id = $1 AND user_id = $2
            """,
            group_id,
            user_id,
        )
        if row is None:
            return None
        return GroupMemberProfile(
            group_id=str(row["group_id"]),
            user_id=str(row["user_id"]),
            card=row["card"],
            nickname=row["nickname"],
        )
