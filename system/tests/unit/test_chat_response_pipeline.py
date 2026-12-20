#!/usr/bin/env python3
# Inari · Chat 回复后处理与回合持久化组件测试
# 文件：system/tests/unit/test_chat_response_pipeline.py
# 版本：随 Inari 仓库统一管理
# 依赖：ports.chat, ports.llm, ports.memory, shared.chat_settings, units.ChatUnit
# 联动：无直接导入方
# 层级：Test — 单元测试
"""Chat 回复后处理与回合持久化组件测试。"""

from __future__ import annotations

from datetime import UTC, datetime
import unittest
from unittest.mock import AsyncMock, MagicMock

from ports.chat import ActorIdentity, ChatRequest
from ports.llm import LlmResponse
from ports.memory import MemoryScope, StoredMessage, TurnJob
from shared.chat_settings import ChatRuntimeSettings
from units.ChatUnit.reply_post_processor import ReplyPostProcessor
from units.ChatUnit.turn_persistence import TurnPersistenceService
from units.ChatUnit.turn_job_processor import TurnJobProcessor
from units.LlmUnit.service import LlmService


def _response(text: str = "正文") -> LlmResponse:
    return LlmResponse(
        text=text,
        model="test-model",
        prompt_tokens=10,
        completion_tokens=5,
        total_tokens=15,
        reasoning_content="reasoning",
        reasoning_tokens=2,
    )


class _TurnStore:
    def __init__(self, *, fail_role: str | None = None) -> None:
        self.fail_role = fail_role
        self.messages: list[dict] = []
        self.retrievals: list[dict] = []
        self.jobs: list[dict] = []

    async def add_message(self, **kwargs):
        if kwargs["role"] == self.fail_role:
            raise RuntimeError("persistence unavailable")
        self.messages.append(kwargs)
        return StoredMessage(
            id=len(self.messages),
            scope=kwargs["scope"],
            user_id=kwargs["user_id"],
            role=kwargs["role"],
            content=kwargs["content"],
            source_msg_id=kwargs["source_msg_id"],
            token_count=kwargs["token_count"],
            metadata=kwargs["metadata"],
            created_at=datetime.now(UTC),
            reasoning_content=kwargs["reasoning_content"],
        )

    async def log_retrieval(self, **kwargs) -> None:
        self.retrievals.append(kwargs)

    async def enqueue_turn_job(self, **kwargs) -> int:
        self.jobs.append(kwargs)
        return 1


class ReplyPostProcessorTest(unittest.IsolatedAsyncioTestCase):
    async def test_cleans_tail_and_limits_unique_approval_hints(self) -> None:
        llm_unit = MagicMock(spec=LlmService)
        processor = ReplyPostProcessor(
            llm_unit=llm_unit,
            chat_settings=ChatRuntimeSettings(style_rewrite_enabled=False),
        )

        result = await processor.process(
            text="结论。\n\n需要我继续展开吗？",
            approval_ids=["a", "a", "b", "c", "d"],
            request_id="req-1",
            scope=MemoryScope("private", "1"),
        )

        self.assertEqual(
            result,
            "结论。\n\n工具调用待管理员审批："
            "/approve a 或 /deny a；/approve b 或 /deny b；/approve c 或 /deny c",
        )

    async def test_rewrite_is_logged_and_cleaned_again(self) -> None:
        llm_unit = MagicMock(spec=LlmService)
        llm_unit.rewrite_style = AsyncMock(
            return_value=(_response("改写正文。\n\n需要我继续吗？"), 12, None)
        )
        llm_unit.log_usage = AsyncMock()
        processor = ReplyPostProcessor(
            llm_unit=llm_unit,
            chat_settings=ChatRuntimeSettings(),
        )
        scope = MemoryScope("private", "1")

        result = await processor.process(
            text="这不是工具问题，而是权限问题。",
            approval_ids=[],
            request_id="req-2",
            scope=scope,
        )

        self.assertEqual(result, "改写正文。")
        llm_unit.log_usage.assert_awaited_once_with(
            "req-2", scope, "style_rewrite", unittest.mock.ANY, 12
        )


class TurnPersistenceServiceTest(unittest.IsolatedAsyncioTestCase):
    async def test_persists_metadata_logs_and_enqueues_complete_turn(self) -> None:
        store = _TurnStore()
        service = TurnPersistenceService(
            store=store,
            chat_settings=ChatRuntimeSettings(extraction_max_attempts=4),
        )
        scope = MemoryScope("group", "9")
        request = ChatRequest(
            scope=str(scope),
            user_id="42",
            text="消息",
            source_msg_id=7,
            identity=ActorIdentity("qq", "42", " 测试用户 "),
        )

        user_record, assistant_record = await service.persist_and_enqueue(
            scope=scope,
            request=request,
            reply_text="回复",
            response=_response(),
            memory_ids=[],
            hits=[],
            injected_tokens=3,
            request_id="req-3",
        )

        self.assertIsNotNone(user_record)
        self.assertIsNotNone(assistant_record)
        self.assertEqual(store.messages[0]["metadata"]["display_name"], "测试用户")
        self.assertEqual(store.messages[1]["reasoning_content"], "reasoning")
        self.assertEqual(store.retrievals[0]["scores"]["_llm"]["model"], "test-model")
        self.assertEqual(store.jobs[0]["max_attempts"], 4)

    async def test_partial_message_failure_does_not_enqueue(self) -> None:
        store = _TurnStore(fail_role="assistant")
        service = TurnPersistenceService(
            store=store,
            chat_settings=ChatRuntimeSettings(),
        )
        scope = MemoryScope("private", "42")

        user_record, assistant_record = await service.persist_and_enqueue(
            scope=scope,
            request=ChatRequest(scope=str(scope), user_id="42", text="消息"),
            reply_text="回复",
            response=_response(),
            memory_ids=[],
            hits=[],
            injected_tokens=0,
            request_id="req-4",
        )

        self.assertIsNotNone(user_record)
        self.assertIsNone(assistant_record)
        self.assertEqual(len(store.retrievals), 1)
        self.assertEqual(store.jobs, [])


class TurnJobProcessorTest(unittest.IsolatedAsyncioTestCase):
    async def test_disabled_extraction_keeps_summary_but_skips_memory_writeback(
        self,
    ) -> None:
        scope = MemoryScope("private", "42")
        job = TurnJob(
            id=1,
            request_id="req-disabled",
            scope=scope,
            user_id="42",
            user_message_id=10,
            assistant_message_id=11,
            attempts=0,
            max_attempts=3,
        )
        now = datetime.now(UTC)
        messages = [
            StoredMessage(10, scope, "42", "user", "消息", None, 1, {}, now),
            StoredMessage(11, scope, "42", "assistant", "回复", None, 1, {}, now),
        ]
        store = MagicMock()
        store.claim_turn_job = AsyncMock(return_value=job)
        store.get_messages_by_ids = AsyncMock(return_value=messages)
        store.mark_turn_job_done = AsyncMock(return_value=True)
        store.fail_turn_job = AsyncMock(return_value=None)
        summary_update = MagicMock()
        summary_update.update = AsyncMock()
        memory_writeback = MagicMock()
        memory_writeback.write = AsyncMock()
        processor = TurnJobProcessor(
            store=store,
            chat_settings=ChatRuntimeSettings(extraction_enabled=False),
            summary_update=summary_update,
            memory_writeback=memory_writeback,
        )

        self.assertEqual(await processor.run_pending_jobs(limit=1), 1)
        summary_update.update.assert_awaited_once_with(scope, "req-disabled")
        memory_writeback.write.assert_not_awaited()
        store.mark_turn_job_done.assert_awaited_once_with(1)


if __name__ == "__main__":
    unittest.main()
