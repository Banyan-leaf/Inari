#!/usr/bin/env python3
# Inari · test_admin_runtime
# 文件：system/tests/unit/test_admin_runtime.py
# 版本：随 Inari 仓库统一管理
# 依赖：adapters.driven.messaging.callback, os, units.McpUnit.service, unittest, unittest.mock
# 联动：无直接导入方
# 层级：Test — 单元/集成测试

"""测试模块：system/tests/unit/test_admin_runtime.py。"""
from __future__ import annotations

import os
import unittest
from unittest.mock import patch

from adapters.driven.messaging.callback import CallbackMessenger, NullMessenger
from units.McpUnit.service import McpUnit


# ============================================================================
# 1. 主要实现
# ============================================================================
class AdminRuntimeDeliveryTest(unittest.IsolatedAsyncioTestCase):
    """AdminRuntimeDeliveryTest：测试用例集合。"""
    async def test_send_to_scope_uses_injected_sender(self) -> None:
        """测试用例：send_to_scope 调用注入的发送函数。"""
        calls: list[tuple[str, str]] = []

        async def sender(scope: str, text: str) -> bool:
            calls.append((scope, text))
            return True

        messenger = CallbackMessenger(sender)
        delivered = await messenger.send_to_scope("private:12345", "测试回复")
        self.assertTrue(delivered)
        self.assertEqual(calls, [("private:12345", "测试回复")])

    def test_mcp_secret_reference_helpers(self) -> None:
        """测试用例：test_mcp_secret_reference_helpers。"""
        with patch.dict(os.environ, {"TEST_MCP_TOKEN": "resolved-secret"}):
            resolved = McpUnit._resolve_secret_refs(
                {"Authorization": "env:TEST_MCP_TOKEN", "X-Plain": "value"}
            )
        self.assertEqual(resolved["Authorization"], "resolved-secret")
        self.assertEqual(resolved["X-Plain"], "value")
        with self.assertRaises(ValueError):
            McpUnit._validate_secret_refs(
                {"Authorization": "Bearer raw-secret"}, "headers"
            )
        McpUnit._validate_secret_refs(
            {"Authorization": "env:TEST_MCP_TOKEN"}, "headers"
        )

    async def test_null_messenger_reports_undelivered(self) -> None:
        """测试用例：未注入通道时返回未送达。"""
        delivered = await NullMessenger().send_to_scope("private:1", "x")
        self.assertFalse(delivered)


if __name__ == "__main__":
    unittest.main()
