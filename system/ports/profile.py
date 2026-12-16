#!/usr/bin/env python3
# Inari · 用户档案端口：QQ 号是身份主键，昵称/群名片只用于展示
# 文件：system/ports/profile.py
# 版本：随 Inari 仓库统一管理
# 依赖：dataclasses, typing
# 联动：被 adapters.driven.persistence.postgres_profiles, adapters.driving.onebot.handlers, tests.unit.test_profile_service, units.ProfileUnit.service 导入
# 层级：L0 — Ports
"""用户档案端口：QQ 号是身份主键，昵称/群名片只用于展示。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


# ============================================================================
# 1. 主要实现
# ============================================================================
@dataclass(frozen=True, slots=True)
class UserProfile:
    """UserProfile：用户档案端口：QQ 号是身份主键，昵称/群名片只用于展示。"""
    platform: str
    user_id: str
    nickname: str | None = None


@dataclass(frozen=True, slots=True)
class GroupMemberProfile:
    """GroupMemberProfile：用户档案端口：QQ 号是身份主键，昵称/群名片只用于展示。"""
    group_id: str
    user_id: str
    card: str | None = None
    nickname: str | None = None


@dataclass(frozen=True, slots=True)
class IdentityView:
    """IdentityView：用户档案端口：QQ 号是身份主键，昵称/群名片只用于展示。"""
    platform: str
    user_id: str
    group_id: str | None
    nickname: str | None
    card: str | None
    display_name: str


class ProfileStore(Protocol):
    """ProfileStore：用户档案端口：QQ 号是身份主键，昵称/群名片只用于展示的端口/协议接口。"""
    async def upsert_user_profile(
        self, *, platform: str, user_id: str, nickname: str | None
    ) -> None: ...

    async def upsert_group_member(
        self,
        *,
        group_id: str,
        user_id: str,
        card: str | None,
        nickname: str | None,
    ) -> None: ...

    async def get_user_profile(
        self, platform: str, user_id: str
    ) -> UserProfile | None: ...

    async def get_group_member(
        self, group_id: str, user_id: str
    ) -> GroupMemberProfile | None: ...


class ProfileServicePort(Protocol):
    """ProfileServicePort：用户档案端口：QQ 号是身份主键，昵称/群名片只用于展示的端口/协议接口。"""
    async def observe(
        self,
        *,
        platform: str,
        user_id: str,
        group_id: str | None,
        card: str | None,
        nickname: str | None,
    ) -> None: ...

    async def whoami(
        self, *, platform: str, user_id: str, group_id: str | None
    ) -> IdentityView: ...
