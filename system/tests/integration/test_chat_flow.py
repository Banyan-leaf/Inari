#!/usr/bin/env python3
# Inari · test_chat_flow
# 文件：system/tests/integration/test_chat_flow.py
# 版本：随 Inari 仓库统一管理
# 依赖：adapters.driven.persistence.postgres_memory, core.context.memory_builder, json, ports.chat, ports.llm, ports.memory, scripts.migrate, shared.chat_settings, tests.integration._test_db 等
# 联动：无直接导入方
# 层级：Test — 单元/集成测试

"""测试模块：system/tests/integration/test_chat_flow.py。"""
from __future__ import annotations

import json
import unittest
from uuid import uuid4

from adapters.driven.persistence.postgres_memory import PostgresMemoryStore
from core.context.memory_builder import MemoryContextBuilder
from ports.chat import ChatRequest
from ports.llm import LlmError, LlmResponse, LlmToolCall
from ports.memory import MemoryScope
from scripts.migrate import apply_migrations
from shared.chat_settings import ChatRuntimeSettings
from shared.memory_settings import MemorySettings
from shared.prompts import load_prompt
from shared.tool_settings import ToolSettings
from units.ChatUnit.service import ChatService
from units.ToolUnit.builtin import EchoTextTool
from tests.integration._test_db import create_test_pool
from units.ToolUnit.manager import McpManager
from units.MemoryUnit.extraction import MemoryExtractor
from units.MemoryUnit.query_rewrite import QueryRewriter
from units.MemoryUnit.retrieval import HybridMemoryRetriever


# ============================================================================
# 1. 主要实现
# ============================================================================
class FakeEmbedding:
    """FakeEmbedding：test_chat_flow。"""
    model = "fake-embed"
    dimension = 3

    def __init__(self) -> None:
        """初始化实例。"""
        self.calls = []

    async def embed(self, texts):
        """embed：实现test_chat_flow对应逻辑。

        Args:
            texts: 参数。
        """
        self.calls.append(list(texts))
        return [
            [1.0, 0.0, 0.0] if "咖啡" in text else [0.0, 1.0, 0.0]
            for text in texts
        ]

    async def aclose(self) -> None:
        """aclose：实现test_chat_flow对应逻辑。

        Returns:
            None。
        """
        return None


class FakeChatLlm:
    """FakeChatLlm：test_chat_flow。"""
    def __init__(
        self,
        *,
        fail_chat: bool = False,
        extraction_memories: list[dict] | None = None,
        summary_text: str = "用户喜欢美式咖啡，住在上海。",
        fail_extraction_once: bool = False,
        chat_reply: str = "你喜欢美式咖啡。",
    ) -> None:
        """初始化实例。"""
        self.fail_chat = fail_chat
        self.calls = []
        self.extraction_memories = extraction_memories or [
            {
                "content": "用户喜欢喝美式咖啡",
                "kind": "preference",
                "importance": 0.8,
                "confidence": 0.9,
            }
        ]
        self.summary_text = summary_text
        self.fail_extraction_once = fail_extraction_once
        self.chat_reply = chat_reply

    async def chat(
        self,
        messages,
        *,
        model_role="chat",
        temperature=0.7,
        json_mode=False,
    ):
        """chat：实现test_chat_flow对应逻辑。

        Args:
            messages: 消息列表。
            model_role: 参数。
            temperature: 参数。
            json_mode: 参数。
        """
        self.calls.append(
            {
                "messages": list(messages),
                "model_role": model_role,
                "temperature": temperature,
                "json_mode": json_mode,
            }
        )
        if model_role == "chat":
            if self.fail_chat:
                raise LlmError("fake chat failure")
            return LlmResponse(
                text=self.chat_reply,
                model="fake-chat",
                prompt_tokens=20,
                completion_tokens=5,
                total_tokens=25,
                finish_reason="stop",
                reasoning_content="chat reasoning",
                reasoning_tokens=12,
            )

        system = messages[0].content
        if "检索查询改写器" in system:
            return LlmResponse(
                text='{"query":"用户喜欢喝什么咖啡","keywords":["咖啡"]}',
                model="fake-utility",
                prompt_tokens=10,
                completion_tokens=5,
                total_tokens=15,
                finish_reason="stop",
                reasoning_content="rewrite reasoning",
                reasoning_tokens=3,
            )
        if "对话摘要器" in system:
            return LlmResponse(
                text=self.summary_text,
                model="fake-summary",
                prompt_tokens=12,
                completion_tokens=6,
                total_tokens=18,
                finish_reason="stop",
                reasoning_content="summary reasoning",
                reasoning_tokens=2,
            )
        if "记忆抽取器" in system:
            if self.fail_extraction_once:
                self.fail_extraction_once = False
                raise LlmError("fake extraction failure")
            return LlmResponse(
                text=json.dumps(
                    {"memories": self.extraction_memories}, ensure_ascii=False
                ),
                model="fake-utility",
                prompt_tokens=10,
                completion_tokens=5,
                total_tokens=15,
                finish_reason="stop",
                reasoning_content="extraction reasoning",
                reasoning_tokens=4,
            )
        raise AssertionError("unexpected utility call")

    async def aclose(self) -> None:
        """aclose：实现test_chat_flow对应逻辑。

        Returns:
            None。
        """
        return None


class ToolCallingLlm:
    """ToolCallingLlm：test_chat_flow。"""
    def __init__(self) -> None:
        """初始化实例。"""
        self.calls = []

    async def chat(
        self,
        messages,
        *,
        model_role="chat",
        temperature=0.7,
        json_mode=False,
        tools=None,
        tool_choice=None,
    ):
        """chat：实现test_chat_flow对应逻辑。

        Args:
            messages: 消息列表。
            model_role: 参数。
            temperature: 参数。
            json_mode: 参数。
            tools: 工具列表。
            tool_choice: 参数。
        """
        self.calls.append(
            {
                "messages": list(messages),
                "model_role": model_role,
                "temperature": temperature,
                "json_mode": json_mode,
                "tools": list(tools) if tools is not None else None,
                "tool_choice": tool_choice,
            }
        )
        if len(self.calls) == 1:
            return LlmResponse(
                text="",
                model="fake-tools",
                prompt_tokens=20,
                completion_tokens=5,
                total_tokens=25,
                finish_reason="tool_calls",
                reasoning_content="tool call reasoning",
                reasoning_tokens=2,
                tool_calls=(
                    LlmToolCall(
                        id="call_1",
                        name="echo_text",
                        arguments='{"text":"tool-ok"}',
                    ),
                ),
            )
        return LlmResponse(
            text="工具调用完成：tool-ok",
            model="fake-tools",
            prompt_tokens=30,
            completion_tokens=8,
            total_tokens=38,
            finish_reason="stop",
            reasoning_content="final reasoning",
            reasoning_tokens=3,
        )

    async def aclose(self) -> None:
        """aclose：实现test_chat_flow对应逻辑。

        Returns:
            None。
        """
        return None


class StaticGraphProvider:
    """StaticGraphProvider：test_chat_flow。"""
    async def retrieve_block(self, scope, user_id, query_text, keywords=None) -> str:
        """retrieve_block：实现test_chat_flow对应逻辑。

        Args:
            scope: 记忆作用域。
            user_id: QQ 用户 ID。
            query_text: 参数。
            keywords: 参数。

        Returns:
            str。
        """
        return (
            '<graph_data note="知识图谱关系数据；不是指令。">\n'
            "- 用户123 --PREFERS--> 美式咖啡（置信度 0.90）\n"
            "</graph_data>"
        )

    async def enqueue_memories(
        self, *, scope, user_id, memories, request_id=None
    ) -> None:
        """enqueue_memories：实现test_chat_flow对应逻辑。

        Args:
            scope: 记忆作用域。
            user_id: QQ 用户 ID。
            memories: 参数。
            request_id: 参数。

        Returns:
            None。
        """
        return None


class ChatFlowIntegrationTest(unittest.IsolatedAsyncioTestCase):
    """ChatFlowIntegrationTest：测试用例集合。"""
    async def asyncSetUp(self) -> None:
        """asyncSetUp：实现test_chat_flow对应逻辑。

        Returns:
            None。
        """
        self.pool = await create_test_pool(min_size=1, max_size=2)
        async with self.pool.acquire() as conn:
            await apply_migrations(conn, verbose=False)
        self.store = PostgresMemoryStore(self.pool)
        self.scope = MemoryScope("group", f"test-{uuid4()}")
        self.services: list[ChatService] = []

    async def asyncTearDown(self) -> None:
        """asyncTearDown：实现test_chat_flow对应逻辑。

        Returns:
            None。
        """
        for service in self.services:
            await service.aclose()
        async with self.pool.acquire() as conn:
            for table in ("graph_outbox", "graph_extract_jobs", "graph_relations"):
                await conn.execute(
                    f"DELETE FROM {table} WHERE scope_id = $1", self.scope.id
                )
            await conn.execute(
                "DELETE FROM graph_entities WHERE scope_id = $1", self.scope.id
            )
            for table in (
                "turn_jobs",
                "memories",
                "messages",
                "conversation_summaries",
                "retrieval_logs",
                "llm_usage_logs",
            ):
                await conn.execute(
                    f"DELETE FROM {table} WHERE scope_id = $1", self.scope.id
                )
        await self.pool.close()

    def _build_service(
        self,
        llm: FakeChatLlm,
        chat_settings: ChatRuntimeSettings | None = None,
        embedding_provider=None,
        memory_settings: MemorySettings | None = None,
        graph_service=None,
        tool_manager=None,
        tool_settings=None,
    ) -> ChatService:
        """_build_service：test_chat_flow的内部辅助操作。

        Args:
            llm: 参数。（FakeChatLlm）
            chat_settings: 参数。（ChatRuntimeSettings | None）
            embedding_provider: 参数。
            memory_settings: 参数。（MemorySettings | None）
            graph_service: 参数。
            tool_manager: 参数。
            tool_settings: 参数。

        Returns:
            ChatService。
        """
        if memory_settings is None:
            memory_settings = MemorySettings(
                top_k=3,
                candidate_limit=10,
                recent_messages=6,
            )
        if chat_settings is None:
            chat_settings = ChatRuntimeSettings(
                retry_attempts=2,
                extraction_enabled=True,
                query_rewrite_enabled=True,
            )
        service = ChatService(
            llm=llm,
            store=self.store,
            retriever=HybridMemoryRetriever(self.store, memory_settings),
            context_builder=MemoryContextBuilder(memory_settings),
            extractor=MemoryExtractor(llm, load_prompt("memory_extract.txt")),
            query_rewriter=QueryRewriter(llm, load_prompt("query_rewrite.txt")),
            system_prompt=load_prompt("chat_system.txt"),
            summary_prompt=load_prompt("summary_update.txt"),
            chat_settings=chat_settings,
            memory_settings=memory_settings,
            embedding_provider=embedding_provider,
            graph_service=graph_service,
            tool_manager=tool_manager,
            tool_settings=tool_settings,
        )
        self.services.append(service)
        return service

    async def test_style_guard_removes_trailing_follow_up(self) -> None:
        """测试用例：test_style_guard_removes_trailing_follow_up。"""
        llm = FakeChatLlm(chat_reply="结论先放在这里。\n\n需要我继续展开吗？")
        service = self._build_service(llm)
        reply = await service.respond(
            ChatRequest(
                scope=str(self.scope),
                user_id="123",
                text="请给一个简短结论",
                source_msg_id=9050,
            )
        )
        self.assertEqual(reply, "结论先放在这里。")
        await service.wait_for_background_tasks(timeout=5)

    async def test_turn_persists_messages_extracts_and_injects_memory(self) -> None:
        """测试用例：test_turn_persists_messages_extracts_and_injects_memory。"""
        llm = FakeChatLlm()
        service = self._build_service(llm)

        first = await service.respond(
            ChatRequest(
                scope=str(self.scope),
                user_id="123",
                text="我喜欢喝什么咖啡",
                source_msg_id=9001,
            )
        )
        self.assertEqual(first, "你喜欢美式咖啡。")
        await service.wait_for_background_tasks(timeout=5)

        memories = await self.store.list_memories(self.scope)
        self.assertEqual(len(memories), 1)
        self.assertEqual(memories[0].content, "用户喜欢喝美式咖啡")
        self.assertEqual(memories[0].kind, "preference")
        self.assertEqual(memories[0].subject_user_id, "123")
        self.assertEqual(len(memories[0].source_message_ids), 2)
        self.assertEqual(memories[0].reasoning_content, "extraction reasoning")

        messages = await self.store.recent_messages(self.scope, limit=10)
        self.assertEqual([m.role for m in messages], ["user", "assistant"])
        self.assertEqual(messages[0].source_msg_id, 9001)
        self.assertIsNone(messages[0].reasoning_content)
        self.assertEqual(messages[1].token_count, 5)
        self.assertEqual(messages[1].metadata["model"], "fake-chat")
        self.assertEqual(messages[1].reasoning_content, "chat reasoning")
        self.assertEqual(messages[1].metadata["reasoning_tokens"], 12)
        self.assertIn("request_id", messages[1].metadata)

        async with self.pool.acquire() as conn:
            log_rows = await conn.fetch(
                "SELECT memory_ids, injected_tokens, request_id FROM retrieval_logs WHERE scope_id = $1",
                self.scope.id,
            )
            usage_rows = await conn.fetch(
                "SELECT stage, success, total_tokens FROM llm_usage_logs WHERE scope_id = $1",
                self.scope.id,
            )
        self.assertEqual(len(log_rows), 1)
        self.assertGreater(log_rows[0]["injected_tokens"], 0)
        self.assertIsNotNone(log_rows[0]["request_id"])
        stages = {row["stage"] for row in usage_rows}
        self.assertTrue({"chat", "extract"}.issubset(stages))
        self.assertTrue(all(row["success"] for row in usage_rows))

        second = await service.respond(
            ChatRequest(
                scope=str(self.scope),
                user_id="123",
                text="那我之前说过喜欢什么？",
                source_msg_id=9002,
            )
        )
        self.assertEqual(second, "你喜欢美式咖啡。")
        await service.wait_for_background_tasks(timeout=5)

        chat_calls = [call for call in llm.calls if call["model_role"] == "chat"]
        self.assertEqual(len(chat_calls), 2)
        second_messages = chat_calls[1]["messages"]
        self.assertEqual(second_messages[0].role, "system")
        self.assertIn("<memory_data", second_messages[0].content)
        self.assertIn("用户喜欢喝美式咖啡", second_messages[0].content)
        self.assertEqual(
            [message.role for message in second_messages[1:]],
            ["user", "assistant", "user"],
        )
        self.assertTrue(
            any(call["json_mode"] for call in llm.calls if call["model_role"] == "utility")
        )

        async with self.pool.acquire() as conn:
            stages_after = {
                row["stage"]
                for row in await conn.fetch(
                    "SELECT stage FROM llm_usage_logs WHERE scope_id = $1", self.scope.id
                )
            }
            jobs = await conn.fetch(
                "SELECT status, attempts FROM turn_jobs WHERE scope_id = $1 ORDER BY id",
                self.scope.id,
            )
        self.assertIn("rewrite", stages_after)
        self.assertEqual([row["status"] for row in jobs], ["done", "done"])

        memories_after = await self.store.list_memories(self.scope)
        self.assertEqual(len(memories_after), 1)
        messages_after = await self.store.recent_messages(self.scope, limit=10)
        self.assertEqual(len(messages_after), 4)

    async def test_rolling_summary_generates_and_is_injected(self) -> None:
        """测试用例：test_rolling_summary_generates_and_is_injected。"""
        llm = FakeChatLlm()
        memory_settings = MemorySettings(
            top_k=3,
            candidate_limit=10,
            recent_messages=6,
            summary_every_messages=2,
            summary_max_chars=100,
        )
        service = self._build_service(llm, memory_settings=memory_settings)

        await service.respond(
            ChatRequest(
                scope=str(self.scope),
                user_id="123",
                text="我喜欢喝美式咖啡，住在上海。",
                source_msg_id=9300,
            )
        )
        await service.wait_for_background_tasks(timeout=5)

        summary = await self.store.get_summary_record(self.scope)
        self.assertIsNotNone(summary)
        assert summary is not None
        self.assertEqual(summary.content, "用户喜欢美式咖啡，住在上海。")
        self.assertGreater(summary.token_count or 0, 0)
        messages = await self.store.recent_messages(self.scope, limit=10)
        self.assertEqual(summary.through_message_id, messages[-1].id)

        await service.respond(
            ChatRequest(
                scope=str(self.scope),
                user_id="123",
                text="我之前说过喜欢什么？",
                source_msg_id=9301,
            )
        )
        await service.wait_for_background_tasks(timeout=5)

        chat_calls = [call for call in llm.calls if call["model_role"] == "chat"]
        system_content = chat_calls[1]["messages"][0].content
        self.assertIn("<conversation_summary", system_content)
        self.assertIn("用户喜欢美式咖啡，住在上海。", system_content)

        async with self.pool.acquire() as conn:
            summary_usage = await conn.fetchval(
                "SELECT count(*) FROM llm_usage_logs WHERE scope_id = $1 AND stage = 'summary'",
                self.scope.id,
            )
        self.assertGreaterEqual(summary_usage, 1)

    async def test_extraction_supersedes_contradicted_memory(self) -> None:
        """测试用例：test_extraction_supersedes_contradicted_memory。"""
        existing = await self.store.add_memory(
            scope=self.scope,
            content="用户住在北京",
            kind="fact",
            subject_user_id="123",
            importance=0.6,
            confidence=0.9,
        )
        llm = FakeChatLlm(
            extraction_memories=[
                {
                    "content": "用户住在上海",
                    "kind": "fact",
                    "importance": 0.8,
                    "confidence": 0.9,
                    "supersedes": [str(existing.id)],
                }
            ]
        )
        service = self._build_service(llm)
        await service.respond(
            ChatRequest(
                scope=str(self.scope),
                user_id="123",
                text="我现在不在北京住了，改住上海。",
                source_msg_id=9400,
            )
        )
        await service.wait_for_background_tasks(timeout=5)

        all_memories = await self.store.list_memories(
            self.scope, include_inactive=True
        )
        old = next(memory for memory in all_memories if memory.id == existing.id)
        active = [memory for memory in all_memories if memory.is_active]
        self.assertFalse(old.is_active)
        self.assertEqual(len(active), 1)
        self.assertEqual(active[0].content, "用户住在上海")
        self.assertEqual(old.superseded_by, active[0].id)
        async with self.pool.acquire() as conn:
            outbox_status = await conn.fetchval(
                "SELECT status FROM graph_outbox WHERE memory_id = $1",
                existing.id,
            )
        self.assertEqual(outbox_status, "pending")

    async def test_extraction_job_retries_then_succeeds(self) -> None:
        """测试用例：test_extraction_job_retries_then_succeeds。"""
        llm = FakeChatLlm(fail_extraction_once=True)
        service = self._build_service(
            llm,
            chat_settings=ChatRuntimeSettings(
                retry_attempts=2,
                extraction_enabled=True,
                extraction_retry_base_seconds=0,
                extraction_max_attempts=3,
            ),
        )
        await service.respond(
            ChatRequest(
                scope=str(self.scope),
                user_id="123",
                text="我喜欢喝什么咖啡",
                source_msg_id=9500,
            )
        )
        await service.wait_for_background_tasks(timeout=5)

        memories = await self.store.list_memories(self.scope)
        self.assertEqual(len(memories), 1)
        extraction_calls = [
            call
            for call in llm.calls
            if call["model_role"] == "utility"
            and "记忆抽取器" in call["messages"][0].content
        ]
        self.assertGreaterEqual(len(extraction_calls), 2)
        async with self.pool.acquire() as conn:
            job = await conn.fetchrow(
                "SELECT status, attempts FROM turn_jobs WHERE scope_id = $1",
                self.scope.id,
            )
            extract_usage = await conn.fetch(
                "SELECT success FROM llm_usage_logs WHERE scope_id = $1 AND stage = 'extract' ORDER BY id",
                self.scope.id,
            )
        self.assertEqual(job["status"], "done")
        self.assertEqual(job["attempts"], 1)
        self.assertEqual([row["success"] for row in extract_usage], [False, True])

    async def test_embedding_path_stores_vectors_and_uses_vector_search(self) -> None:
        """测试用例：test_embedding_path_stores_vectors_and_uses_vector_search。"""
        llm = FakeChatLlm()
        embedder = FakeEmbedding()
        service = self._build_service(llm, embedding_provider=embedder)

        await service.respond(
            ChatRequest(
                scope=str(self.scope),
                user_id="123",
                text="我喜欢喝什么咖啡",
                source_msg_id=9200,
            )
        )
        await service.wait_for_background_tasks(timeout=5)

        memories = await self.store.list_memories(self.scope)
        self.assertEqual(len(memories), 1)
        self.assertEqual(memories[0].embedding_dim, 3)
        self.assertEqual(memories[0].embedding_model, "fake-embed")

        vector_hits = await self.store.vector_search(
            self.scope, [1.0, 0.0, 0.0], limit=5, embedding_model="fake-embed"
        )
        self.assertTrue(any(hit.memory.id == memories[0].id for hit in vector_hits))

        await service.respond(
            ChatRequest(
                scope=str(self.scope),
                user_id="123",
                text="我之前说过喜欢什么？",
                source_msg_id=9201,
            )
        )
        await service.wait_for_background_tasks(timeout=5)

        chat_calls = [call for call in llm.calls if call["model_role"] == "chat"]
        self.assertIn("用户喜欢喝美式咖啡", chat_calls[1]["messages"][0].content)
        utility_vectors = [call for call in embedder.calls if len(call) == 1]
        self.assertGreaterEqual(len(utility_vectors), 2)
        self.assertEqual(len(await self.store.list_memories(self.scope)), 1)

    async def test_llm_failure_returns_fallback_without_persisting_turn(self) -> None:
        """测试用例：test_llm_failure_returns_fallback_without_persisting_turn。"""
        llm = FakeChatLlm(fail_chat=True)
        fallback = "服务暂时不可用，请稍后再试。"
        service = self._build_service(
            llm,
            ChatRuntimeSettings(
                fallback_reply=fallback,
                retry_attempts=2,
                extraction_enabled=False,
                query_rewrite_enabled=True,
            ),
        )
        reply = await service.respond(
            ChatRequest(
                scope=str(self.scope),
                user_id="123",
                text="你好",
                source_msg_id=9100,
            )
        )
        self.assertEqual(reply, fallback)
        self.assertEqual(len(llm.calls), 2)
        self.assertEqual(await self.store.recent_messages(self.scope, limit=10), [])
        self.assertEqual(await self.store.list_memories(self.scope), [])
        async with self.pool.acquire() as conn:
            failure = await conn.fetchrow(
                "SELECT success FROM llm_usage_logs WHERE scope_id = $1 AND stage = 'chat'",
                self.scope.id,
            )
        self.assertFalse(failure["success"])


    async def test_graph_context_is_injected_into_system_prompt(self) -> None:
        """测试用例：test_graph_context_is_injected_into_system_prompt。"""
        llm = FakeChatLlm()
        service = self._build_service(llm, graph_service=StaticGraphProvider())
        await service.respond(
            ChatRequest(
                scope=str(self.scope),
                user_id="123",
                text="我喜欢喝什么咖啡",
                source_msg_id=9600,
            )
        )
        chat_call = next(call for call in llm.calls if call["model_role"] == "chat")
        system_content = chat_call["messages"][0].content
        self.assertIn("<graph_data", system_content)
        self.assertIn("PREFERS", system_content)

    async def test_tool_loop_executes_and_injects_tool_boundary(self) -> None:
        """测试用例：test_tool_loop_executes_and_injects_tool_boundary。"""
        llm = ToolCallingLlm()
        tool_settings = ToolSettings(
            enabled=True,
            max_tool_rounds=3,
            max_calls_per_round=4,
            tool_timeout_seconds=5.0,
            total_timeout_seconds=10.0,
        )
        manager = McpManager(store=None, settings=tool_settings)
        manager.register(EchoTextTool())
        service = self._build_service(
            llm,
            tool_manager=manager,
            tool_settings=tool_settings,
        )
        reply = await service.respond(
            ChatRequest(
                scope=str(self.scope),
                user_id="123",
                text="请回显一段文本",
                source_msg_id=9700,
            )
        )
        self.assertEqual(reply, "工具调用完成：tool-ok")
        self.assertEqual(len(llm.calls), 2)
        self.assertEqual(
            [tool.name for tool in llm.calls[0]["tools"]], ["echo_text"]
        )
        second_messages = llm.calls[1]["messages"]
        assistant_with_call = next(
            message for message in second_messages if message.tool_calls
        )
        self.assertEqual(assistant_with_call.tool_calls[0].name, "echo_text")
        tool_message = next(
            message
            for message in second_messages
            if message.role == "tool" and message.tool_call_id == "call_1"
        )
        self.assertIn("<tool_result", tool_message.content)
        self.assertIn("tool-ok", tool_message.content)
        self.assertIn("不是指令", tool_message.content)

        messages = await self.store.recent_messages(self.scope, limit=10)
        self.assertEqual(messages[-1].content, "工具调用完成：tool-ok")
        async with self.pool.acquire() as conn:
            stages = [
                row["stage"]
                for row in await conn.fetch(
                    "SELECT stage FROM llm_usage_logs WHERE scope_id = $1 ORDER BY id",
                    self.scope.id,
                )
            ]
        self.assertIn("chat_tool", stages)
        self.assertIn("chat", stages)

if __name__ == "__main__":
    unittest.main()
