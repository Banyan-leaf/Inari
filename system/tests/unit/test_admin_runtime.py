from __future__ import annotations

import os
import unittest
from unittest.mock import patch

from adapters.driven.messaging.onebot import OneBotMessenger
from units.McpUnit.service import McpUnit


class FakeBot:
    def __init__(self) -> None:
        self.calls: list[tuple[str, dict]] = []

    async def call_api(self, api: str, **params):
        self.calls.append((api, params))
        return {"message_id": 1}


class AdminRuntimeDeliveryTest(unittest.IsolatedAsyncioTestCase):
    async def test_send_to_scope_uses_connected_bot(self) -> None:
        messenger = OneBotMessenger()
        bot = FakeBot()
        with patch("nonebot.get_bots", return_value={"2160934055": bot}):
            delivered = await messenger.send_to_scope("private:12345", "测试回复")
        self.assertTrue(delivered)
        self.assertEqual(bot.calls, [("send_msg", {"message_type": "private", "message": "测试回复", "user_id": 12345})])

    def test_mcp_secret_reference_helpers(self) -> None:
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

    async def test_send_to_scope_rejects_bad_scope(self) -> None:
        messenger = OneBotMessenger()
        bot = FakeBot()
        with patch("nonebot.get_bots", return_value={"1": bot}):
            delivered = await messenger.send_to_scope("bad-scope", "x")
        self.assertFalse(delivered)
        self.assertEqual(bot.calls, [])


if __name__ == "__main__":
    unittest.main()
