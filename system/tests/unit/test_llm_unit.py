#!/usr/bin/env python3
# Inari · test_llm_unit
# 文件：system/tests/unit/test_llm_unit.py
# 版本：随 Inari 仓库统一管理
# 依赖：ports.llm, ports.memory, shared.chat_settings, units.LlmUnit.service, unittest
# 联动：无直接导入方
# 层级：Test — 单元/集成测试

"""测试模块：system/tests/unit/test_llm_unit.py。"""
from __future__ import annotations

import unittest

from ports.llm import LlmMessage, LlmResponse, LlmToolSpec
from ports.memory import MemoryScope
from shared.chat_settings import ChatRuntimeSettings
from units.LlmUnit.service import LlmService


# ============================================================================
# 1. 主要实现
# ============================================================================
def response(text="回答"):
    """response：实现test_llm_unit对应逻辑。

    Args:
        text: 文本内容。
    """
    return LlmResponse(
        text=text,
        model="test-model",
        prompt_tokens=10,
        completion_tokens=5,
        total_tokens=15,
        reasoning_content=None,
        reasoning_tokens=2,
    )


class FakeLlm:
    """FakeLlm：test_llm_unit。"""
    def __init__(self, failures: int = 0) -> None:
        """初始化实例。"""
        self.failures = failures
        self.calls = []

    async def chat(self, messages, **kwargs):
        """chat：实现test_llm_unit对应逻辑。

        Args:
            messages: 消息列表。
            kwargs: 可变关键字参数。
        """
        self.calls.append((messages, kwargs))
        if self.failures > 0:
            self.failures -= 1
            raise RuntimeError("temporary failure")
        return response()


class FakeStore:
    """FakeStore：test_llm_unit。"""
    def __init__(self) -> None:
        """初始化实例。"""
        self.records = []

    async def log_llm_usage(self, record):
        """log_llm_usage：实现test_llm_unit对应逻辑。

        Args:
            record: 参数。
        """
        self.records.append(record)


class LlmServiceTest(unittest.IsolatedAsyncioTestCase):
    """LlmServiceTest：测试用例集合。"""
    async def test_chat_retries_and_passes_tools(self) -> None:
        """测试用例：test_chat_retries_and_passes_tools。"""
        llm = FakeLlm(failures=1)
        service = LlmService(
            llm=llm,
            store=FakeStore(),
            chat_settings=ChatRuntimeSettings(retry_attempts=2),
        )
        tool = LlmToolSpec(name="echo", description="echo", parameters={})
        result, latency_ms, error = await service.complete_chat(
            [LlmMessage(role="user", content="hi")], tools=[tool]
        )
        self.assertIsNotNone(result)
        self.assertEqual(result.text, "回答")
        self.assertIsNone(error)
        self.assertGreaterEqual(latency_ms, 0)
        self.assertEqual(len(llm.calls), 2)
        self.assertEqual(llm.calls[0][1]["model_role"], "chat")
        self.assertEqual(llm.calls[0][1]["temperature"], 0.7)
        self.assertEqual(len(llm.calls[0][1]["tools"]), 1)

    async def test_chat_failure_returns_error_type(self) -> None:
        """测试用例：test_chat_failure_returns_error_type。"""
        service = LlmService(
            llm=FakeLlm(failures=1),
            store=FakeStore(),
            chat_settings=ChatRuntimeSettings(retry_attempts=1),
        )
        result, _, error = await service.complete_chat([])
        self.assertIsNone(result)
        self.assertEqual(error, "RuntimeError")

    async def test_rewrite_style_uses_utility_prompt(self) -> None:
        """测试用例：test_rewrite_style_uses_utility_prompt。"""
        llm = FakeLlm()
        service = LlmService(llm=llm, store=FakeStore(), chat_settings=ChatRuntimeSettings())
        result, _, error = await service.rewrite_style("这不是工具问题，而是权限问题。")
        self.assertIsNotNone(result)
        self.assertIsNone(error)
        self.assertEqual(llm.calls[0][1]["model_role"], "utility")
        self.assertIn("文风编辑", llm.calls[0][0][0].content)

    async def test_utility_and_usage_record(self) -> None:
        """测试用例：test_utility_and_usage_record。"""
        llm = FakeLlm()
        store = FakeStore()
        service = LlmService(llm=llm, store=store, chat_settings=ChatRuntimeSettings())
        result, latency_ms, error = await service.complete_utility(
            [LlmMessage(role="user", content="summary")], temperature=0.2
        )
        self.assertIsNotNone(result)
        self.assertIsNone(error)
        self.assertEqual(llm.calls[0][1]["model_role"], "utility")
        self.assertEqual(llm.calls[0][1]["temperature"], 0.2)
        await service.log_usage("req-1", MemoryScope("private", "1"), "summary", result, latency_ms)
        record = store.records[0]
        self.assertEqual(record.request_id, "req-1")
        self.assertEqual(record.stage, "summary")
        self.assertEqual(record.model, "test-model")
        self.assertEqual(record.reasoning_tokens, 2)


if __name__ == "__main__":
    unittest.main()
