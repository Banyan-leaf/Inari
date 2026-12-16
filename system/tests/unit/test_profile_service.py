#!/usr/bin/env python3
# Inari · test_profile_service
# 文件：system/tests/unit/test_profile_service.py
# 版本：随 Inari 仓库统一管理
# 依赖：ports.profile, units.ProfileUnit.service, unittest
# 联动：无直接导入方
# 层级：Test — 单元/集成测试

"""测试模块：system/tests/unit/test_profile_service.py。"""
from __future__ import annotations

import unittest

from ports.profile import GroupMemberProfile, UserProfile
from units.ProfileUnit.service import ProfileService


# ============================================================================
# 1. 主要实现
# ============================================================================
class FakeProfileStore:
    """FakeProfileStore：test_profile_service。"""
    def __init__(self) -> None:
        """初始化实例。"""
        self.users = {}
        self.members = {}

    async def upsert_user_profile(self, *, platform, user_id, nickname):
        """upsert_user_profile：实现test_profile_service对应逻辑。

        Args:
            platform: 参数。
            user_id: QQ 用户 ID。
            nickname: 参数。
        """
        self.users[(platform, user_id)] = nickname

    async def upsert_group_member(self, *, group_id, user_id, card, nickname):
        """upsert_group_member：实现test_profile_service对应逻辑。

        Args:
            group_id: 参数。
            user_id: QQ 用户 ID。
            card: 参数。
            nickname: 参数。
        """
        self.members[(group_id, user_id)] = (card, nickname)

    async def get_user_profile(self, platform, user_id):
        """get_user_profile：实现test_profile_service对应逻辑。

        Args:
            platform: 参数。
            user_id: QQ 用户 ID。
        """
        name = self.users.get((platform, user_id))
        if name is None:
            return None
        return UserProfile(platform=platform, user_id=user_id, nickname=name)

    async def get_group_member(self, group_id, user_id):
        """get_group_member：实现test_profile_service对应逻辑。

        Args:
            group_id: 参数。
            user_id: QQ 用户 ID。
        """
        value = self.members.get((group_id, user_id))
        if value is None:
            return None
        card, nickname = value
        return GroupMemberProfile(
            group_id=group_id, user_id=user_id, card=card, nickname=nickname
        )


class ProfileServiceTest(unittest.IsolatedAsyncioTestCase):
    """ProfileServiceTest：测试用例集合。"""
    async def test_observe_persists_user_and_group_profiles(self) -> None:
        """测试用例：test_observe_persists_user_and_group_profiles。"""
        store = FakeProfileStore()
        service = ProfileService(store)
        await service.observe(
            platform="qq",
            user_id="111",
            group_id="9",
            card="  策划-小明  ",
            nickname="小明",
        )
        self.assertEqual(store.users[("qq", "111")], "小明")
        self.assertEqual(store.members[("9", "111")], ("策划-小明", "小明"))
        view = await service.whoami(platform="qq", user_id="111", group_id="9")
        self.assertEqual(view.display_name, "策划-小明")
        self.assertEqual(view.user_id, "111")

    async def test_whoami_falls_back_from_card_to_nickname_to_qq(self) -> None:
        """测试用例：test_whoami_falls_back_from_card_to_nickname_to_qq。"""
        store = FakeProfileStore()
        service = ProfileService(store)
        await service.observe(
            platform="qq", user_id="222", group_id="9", card="", nickname="小红"
        )
        view = await service.whoami(platform="qq", user_id="222", group_id="9")
        self.assertEqual(view.card, None)
        self.assertEqual(view.display_name, "小红")
        missing = await service.whoami(platform="qq", user_id="333", group_id="9")
        self.assertEqual(missing.display_name, "QQ333")
        self.assertIsNone(missing.card)
        self.assertIsNone(missing.nickname)


if __name__ == "__main__":
    unittest.main()
