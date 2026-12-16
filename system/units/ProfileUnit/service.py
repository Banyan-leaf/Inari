#!/usr/bin/env python3
# Inari · 用户档案应用单元：维护 QQ 昵称/群名片并提供身份查询
# 文件：system/units/ProfileUnit/service.py
# 版本：随 Inari 仓库统一管理
# 依赖：core.utils.text, logging, ports.profile
# 联动：被 composition.runtime, tests.unit.test_profile_service 导入
# 层级：L2 — 业务单元
"""用户档案应用单元：维护 QQ 昵称/群名片并提供身份查询。"""

from __future__ import annotations

import logging

from core.utils.text import normalize_display_name
from ports.profile import IdentityView, ProfileStore

logger = logging.getLogger(__name__)


# ============================================================================
# 1. 主要实现
# ============================================================================
class ProfileService:
    """ProfileService：用户档案应用单元：维护 QQ 昵称/群名片并提供身份查询。"""
    def __init__(self, store: ProfileStore) -> None:
        """初始化实例。"""
        self._store = store

    async def observe(
        self,
        *,
        platform: str,
        user_id: str,
        group_id: str | None,
        card: str | None,
        nickname: str | None,
    ) -> None:
        """observe：实现用户档案应用单元：维护 QQ 昵称/群名片并提供身份查询对应逻辑。

        Args:
            platform: 参数。（str）
            user_id: QQ 用户 ID。（str）
            group_id: 参数。（str | None）
            card: 参数。（str | None）
            nickname: 参数。（str | None）

        Returns:
            None。
        """
        nickname_value = normalize_display_name(nickname) or None
        card_value = normalize_display_name(card) or None
        try:
            if nickname_value is not None:
                await self._store.upsert_user_profile(
                    platform=platform, user_id=user_id, nickname=nickname_value
                )
            if group_id is not None:
                await self._store.upsert_group_member(
                    group_id=group_id,
                    user_id=user_id,
                    card=card_value,
                    nickname=nickname_value,
                )
        except Exception as exc:  # noqa: BLE001 - profile persistence is best effort
            logger.warning("profile persistence failed: %s", type(exc).__name__)

    async def whoami(
        self, *, platform: str, user_id: str, group_id: str | None
    ) -> IdentityView:
        """whoami：实现用户档案应用单元：维护 QQ 昵称/群名片并提供身份查询对应逻辑。

        Args:
            platform: 参数。（str）
            user_id: QQ 用户 ID。（str）
            group_id: 参数。（str | None）

        Returns:
            IdentityView。
        """
        profile = await self._store.get_user_profile(platform, user_id)
        member = (
            await self._store.get_group_member(group_id, user_id)
            if group_id is not None
            else None
        )
        nickname = (profile.nickname if profile else None) or (
            member.nickname if member else None
        )
        card = member.card if member else None
        display_name = card or nickname or f"QQ{user_id}"
        return IdentityView(
            platform=platform,
            user_id=user_id,
            group_id=group_id,
            nickname=nickname,
            card=card,
            display_name=display_name,
        )
