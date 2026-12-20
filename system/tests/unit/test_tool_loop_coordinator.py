#!/usr/bin/env python3
# Inari · Chat 在线工具循环协调器测试
# 文件：system/tests/unit/test_tool_loop_coordinator.py
# 版本：随 Inari 仓库统一管理
# 依赖：ports.chat, ports.llm, ports.memory, shared.tool_settings, units.ChatUnit.tool_loop_coordinator, unittest
# 联动：无直接导入方
# 层级：Test — 单元测试
"""Chat 在线工具循环协调器测试。"""

from __future__ import annotations

import unittest
from unittest.mock import AsyncMock, MagicMock

from ports.chat import ChatRequest
from ports.llm import LlmMessage, LlmResponse, LlmToolSpec
from ports.memory import MemoryScope
from shared.tool_settings import ToolSettings
from units.ChatUnit.tool_loop_coordinator import ToolLoopCoordinator
from units.LlmUnit.service import LlmService


def _response(text: str = "完成") -> LlmResponse:
    return LlmResponse(
        text=text,
        model="test-model",
        prompt_tokens=4,
        completion_tokens=2,
        total_tokens=6,
    )


class _ToolManager:
    def __init__(self, *, specs=None, catalog_text: str = "目录") -> None:
        self.specs = list(specs or [])
        self.catalog_text = catalog_text
        self.queries: list[str] = []

    def tool_catalog(self, **kwargs) -> str:
        return self.catalog_text

    def list_tool_specs(self, **kwargs):
        self.queries.append(kwargs["query"])
        return self.specs

    async def execute_tool_call(self, name, raw_arguments, context):
        raise AssertionError("not expected")

    async def reject_tool_call(self, name, raw_arguments, context, reason, error_type="ToolLimitExceeded"):
        raise AssertionError("not expected")

    def format_tool_result(self, tool_name, result) -> str:
        raise AssertionError("not expected")


class ToolLoopCoordinatorTest(unittest.IsolatedAsyncioTestCase):
    async def test_plain_completion_when_no_tools_are_visible(self) -> None:
        llm_unit = MagicMock(spec=LlmService)
        llm_unit.complete_chat = AsyncMock(return_value=(_response(), 7, None))
        manager = _ToolManager()
        coordinator = ToolLoopCoordinator(
            tool_manager=manager,
            tool_settings=ToolSettings(),
            llm_unit=llm_unit,
        )

        outcome = await coordinator.complete(
            messages=[LlmMessage(role="user", content="问题")],
            scope=MemoryScope("private", "42"),
            request=ChatRequest(scope="private:42", user_id="42", text="问题"),
            request_id="req-plain",
            query_text="历史\n问题",
        )

        self.assertEqual(outcome.response, _response())
        self.assertEqual(outcome.latency_ms, 7)
        self.assertEqual(manager.queries, ["历史\n问题"])
        llm_unit.complete_chat.assert_awaited_once()

    async def test_visible_tool_runs_loop_and_catalog_is_injected(self) -> None:
        spec = LlmToolSpec(
            name="echo",
            description="echo",
            parameters={"type": "object"},
        )
        manager = _ToolManager(specs=[spec])
        llm_unit = MagicMock(spec=LlmService)
        llm_unit.complete_chat = AsyncMock(return_value=(_response(), 5, None))
        llm_unit.log_usage = AsyncMock()
        settings = ToolSettings(two_level_enabled=True)
        coordinator = ToolLoopCoordinator(
            tool_manager=manager,
            tool_settings=settings,
            llm_unit=llm_unit,
        )
        request = ChatRequest(scope="group:9", user_id="42", text="问题")
        scope = MemoryScope("group", "9")

        self.assertEqual(coordinator.catalog(scope, request), "目录")
        outcome = await coordinator.complete(
            messages=[LlmMessage(role="user", content="问题")],
            scope=scope,
            request=request,
            request_id="req-tool",
            query_text="问题",
        )

        self.assertTrue(outcome.response is not None)
        self.assertIsNone(outcome.error_type)
        called_tools = llm_unit.complete_chat.await_args.kwargs["tools"]
        self.assertEqual(called_tools, [spec])


if __name__ == "__main__":
    unittest.main()
