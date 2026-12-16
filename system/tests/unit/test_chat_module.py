#!/usr/bin/env python3
# Inari · test_chat_module
# 文件：system/tests/unit/test_chat_module.py
# 版本：随 Inari 仓库统一管理
# 依赖：ports.admin, ports.chat, ports.db.admin, ports.db.memory, ports.db.tools, ports.memory, ports.tools, unittest, verticals.ChatModule.service
# 联动：无直接导入方
# 层级：Test — 单元/集成测试

"""测试模块：system/tests/unit/test_chat_module.py。"""
from __future__ import annotations

import unittest

from ports.chat import ChatRequest
from verticals.ChatModule.service import ChatModule


# ============================================================================
# 1. 主要实现
# ============================================================================
class FakeResponder:
    """FakeResponder：test_chat_module。"""
    def __init__(self) -> None:
        """初始化实例。"""
        self.requests = []

    async def respond(self, request):
        """respond：实现test_chat_module对应逻辑。

        Args:
            request: 标准化请求对象。
        """
        self.requests.append(request)
        return "回复"


class FakeScheduler:
    """FakeScheduler：test_chat_module。"""
    def __init__(self) -> None:
        """初始化实例。"""
        self.submissions = []

    def submit(self, action, *, scope, user_id, is_group):
        """submit：实现test_chat_module对应逻辑。

        Args:
            action: 参数。
            scope: 记忆作用域。
            user_id: QQ 用户 ID。
            is_group: 参数。
        """
        self.submissions.append((action, scope, user_id, is_group))

    async def close(self):
        """close：实现test_chat_module对应逻辑。"""
        return None


class ChatModuleTest(unittest.IsolatedAsyncioTestCase):
    """ChatModuleTest：测试用例集合。"""
    async def test_submit_runs_responder_and_delivers_reply(self) -> None:
        """测试用例：test_submit_runs_responder_and_delivers_reply。"""
        responder = FakeResponder()
        scheduler = FakeScheduler()
        delivered = []
        request = ChatRequest(scope="group:1", user_id="u1", text="你好")

        async def deliver(text: str) -> None:
            delivered.append(text)

        module = ChatModule(responder=responder, scheduler=scheduler)
        module.submit(request, deliver, is_group=True)
        self.assertEqual(responder.requests, [])
        self.assertEqual(scheduler.submissions[0][1:], ("group:1", "u1", True))
        await scheduler.submissions[0][0]()
        self.assertEqual(responder.requests, [request])
        self.assertEqual(delivered, ["回复"])


class PortCompatibilityTest(unittest.TestCase):
    """PortCompatibilityTest：测试用例集合。"""
    def test_db_ports_re_export_same_types(self) -> None:
        """测试用例：test_db_ports_re_export_same_types。"""
        from ports.admin import AdminService as TopAdmin
        from ports.db.admin import AdminService as DbAdmin
        from ports.db.memory import MemoryScope as DbScope
        from ports.db.tools import ToolApproval as DbApproval
        from ports.memory import MemoryScope as TopScope
        from ports.tools import ToolApproval as TopApproval

        self.assertIs(TopScope, DbScope)
        self.assertIs(TopApproval, DbApproval)
        self.assertIs(TopAdmin, DbAdmin)


if __name__ == "__main__":
    unittest.main()
