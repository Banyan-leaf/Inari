#!/usr/bin/env python3
# Inari · test_router
# 文件：system/tests/unit/test_router.py
# 版本：随 Inari 仓库统一管理
# 依赖：core.router, unittest
# 联动：无直接导入方
# 层级：Test — 单元/集成测试

"""测试模块：system/tests/unit/test_router.py。"""
from __future__ import annotations

import unittest

from core.router import InboundRoute, Router


# ============================================================================
# 1. 主要实现
# ============================================================================
def inbound(**overrides):
    """inbound：实现test_router对应逻辑。

    Args:
        overrides: 可变关键字参数。
    """
    values = {
        "scope": "private:1001",
        "user_id": "1001",
        "text": "hello",
        "is_admin": False,
        "is_group": False,
        "mentioned_bot": False,
        "reply_to_bot": False,
        "from_self": False,
    }
    values.update(overrides)
    return InboundRoute(**values)


class RouterTest(unittest.TestCase):
    """RouterTest：测试用例集合。"""
    def setUp(self) -> None:
        """setUp：实现test_router对应逻辑。

        Returns:
            None。
        """
        self.router = Router(command_prefixes=("/",), memory_enabled=True, approval_enabled=True)

    def test_private_message_routes_to_chat(self) -> None:
        """测试用例：test_private_message_routes_to_chat。"""
        decision = self.router.route(inbound())
        self.assertEqual(decision.kind, "chat")

    def test_group_requires_mention_or_reply(self) -> None:
        """测试用例：test_group_requires_mention_or_reply。"""
        silence = self.router.route(inbound(scope="group:9", is_group=True, text="hello"))
        self.assertEqual(silence.kind, "ignore")
        self.assertEqual(silence.reason, "not_addressed")

        mentioned = self.router.route(
            inbound(scope="group:9", is_group=True, text="hello", mentioned_bot=True)
        )
        self.assertEqual(mentioned.kind, "chat")

        replied = self.router.route(
            inbound(scope="group:9", is_group=True, text="hello", reply_to_bot=True)
        )
        self.assertEqual(replied.kind, "chat")

    def test_self_and_empty_messages_are_ignored(self) -> None:
        """测试用例：test_self_and_empty_messages_are_ignored。"""
        self.assertEqual(self.router.route(inbound(from_self=True)).kind, "ignore")
        self.assertEqual(self.router.route(inbound(text="   ")).reason, "empty")

    def test_commands_are_protocol_independent(self) -> None:
        """测试用例：test_commands_are_protocol_independent。"""
        for command, kind in (("ping", "command"), ("help", "command"), ("whoami", "command"), ("memory", "memory")):
            decision = self.router.route(inbound(text=f"/{command}"))
            self.assertEqual(decision.kind, kind)
            self.assertEqual(decision.command, command)

    def test_memory_commands_and_phrase(self) -> None:
        """测试用例：test_memory_commands_and_phrase。"""
        forget = self.router.route(inbound(text="/forget me"))
        self.assertEqual((forget.kind, forget.command, forget.arguments), ("memory", "forget", ("me",)))
        phrase = self.router.route(inbound(text="忘掉我"))
        self.assertEqual((phrase.kind, phrase.command), ("memory", "forget_me"))
        forget_all = self.router.route(inbound(text="/forget-all", is_admin=True))
        self.assertEqual((forget_all.kind, forget_all.command), ("memory", "forget_all"))
        self.assertEqual(
            self.router.route(inbound(text="/forget-all", is_admin=False)).kind,
            "ignore",
        )

    def test_approval_commands_require_admin(self) -> None:
        """测试用例：test_approval_commands_require_admin。"""
        admin = self.router.route(inbound(text="/approve id code", is_admin=True))
        self.assertEqual((admin.kind, admin.command, admin.arguments), ("approval", "approve", ("id", "code")))
        self.assertEqual(self.router.route(inbound(text="/deny id", is_admin=False)).kind, "ignore")
        self.assertEqual(self.router.route(inbound(text="/approve id", is_admin=False)).kind, "ignore")

    def test_unknown_or_disabled_commands_are_ignored(self) -> None:
        """测试用例：test_unknown_or_disabled_commands_are_ignored。"""
        self.assertEqual(self.router.route(inbound(text="/unknown")).kind, "ignore")
        disabled = Router(memory_enabled=False, approval_enabled=False)
        self.assertEqual(disabled.route(inbound(text="/memory")).kind, "ignore")
        self.assertEqual(disabled.route(inbound(text="忘掉我")).kind, "chat")
        self.assertEqual(disabled.route(inbound(text="/approve id", is_admin=True)).kind, "ignore")

    def test_unaddressed_group_command_is_ignored(self) -> None:
        """测试用例：test_unaddressed_group_command_is_ignored。"""
        decision = self.router.route(
            inbound(scope="group:9", is_group=True, text="/ping", mentioned_bot=False)
        )
        self.assertEqual(decision.kind, "ignore")


if __name__ == "__main__":
    unittest.main()
