#!/usr/bin/env python3
# Inari · test_m0_core
# 文件：system/tests/unit/test_m0_core.py
# 版本：随 Inari 仓库统一管理
# 依赖：adapters.driving.onebot.addressing, asyncio, ports.chat, units.ChatUnit.service, unittest
# 联动：无直接导入方
# 层级：Test — 单元/集成测试

"""测试模块：system/tests/unit/test_m0_core.py。"""
import asyncio
import unittest

from adapters.driving.onebot.addressing import RecentSentMessages
from ports.chat import ChatRequest
from units.ChatUnit.service import PlaceholderChatService


# ============================================================================
# 1. 主要实现
# ============================================================================
class RecentSentMessagesTest(unittest.TestCase):
    """RecentSentMessagesTest：测试用例集合。"""
    def test_contains_and_eviction(self) -> None:
        """测试用例：test_contains_and_eviction。"""
        tracker = RecentSentMessages(maxlen=2)
        tracker.add(10)
        tracker.add(11)
        tracker.add(10)  # 重复不挤掉 11
        self.assertIn(10, tracker)
        self.assertIn(11, tracker)
        tracker.add(12)
        self.assertNotIn(10, tracker)
        self.assertIn(11, tracker)
        self.assertIn(12, tracker)


class PlaceholderChatServiceTest(unittest.TestCase):
    """PlaceholderChatServiceTest：测试用例集合。"""
    def test_returns_configured_reply(self) -> None:
        """测试用例：test_returns_configured_reply。"""
        service = PlaceholderChatService("占位回复")
        request = ChatRequest(scope="group:1", user_id="2", text="你好")
        result = asyncio.run(service.respond(request))
        self.assertEqual(result, "占位回复")


if __name__ == "__main__":
    unittest.main()
