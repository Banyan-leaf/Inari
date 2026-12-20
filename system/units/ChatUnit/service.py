#!/usr/bin/env python3
# Inari · 对话单元：占位回复与 M1 真实对话/记忆链路
# 文件：system/units/ChatUnit/service.py
# 版本：随 Inari 仓库统一管理
# 依赖：asyncio, core.context.memory_builder, core.context.pipeline, core.dialog.builder, core.dialog.style_guard, core.tool_calling.runner, logging, ports.chat, ports.embedding, ports.graph, ports.llm 等
# 联动：被 composition.bootstrap, composition.runtime, tests.integration.test_chat_flow, tests.unit.test_m0_core 导入
# 层级：L2 — 业务单元
"""对话单元：占位回复与 M1 真实对话/记忆链路。"""

from __future__ import annotations

import logging
from uuid import uuid4

from core.context.memory_builder import MemoryContextBuilder
from core.context.pipeline import ContextPipeline
from core.dialog.builder import DialogBuilder
from ports.chat import ActorIdentity, ChatRequest
from ports.context import ChatContextStore
from ports.embedding import EmbeddingProvider
from ports.graph import GraphContextProvider
from ports.llm import LlmClient
from ports.memory import MemoryScope
from shared.chat_settings import ChatRuntimeSettings
from shared.memory_settings import MemorySettings
from shared.tool_settings import ToolSettings
from shared.observability import emit_event, set_request_id
from ports.tools import ToolManager
from units.MemoryUnit.extraction import MemoryExtractor
from units.MemoryUnit.query_rewrite import QueryRewriter
from units.MemoryUnit.retrieval import HybridMemoryRetriever
from units.LlmUnit.service import LlmService
from units.ChatUnit.reply_post_processor import ReplyPostProcessor
from units.ChatUnit.memory_writeback import MemoryWritebackService
from units.ChatUnit.summary_update import SummaryUpdateService
from units.ChatUnit.tool_loop_coordinator import ToolLoopCoordinator
from units.ChatUnit.turn_job_processor import TurnJobProcessor
from units.ChatUnit.turn_persistence import TurnPersistenceService

logger = logging.getLogger(__name__)


# ============================================================================
# 1. 主要实现
# ============================================================================
class PlaceholderChatService:
    """不调用 LLM，只返回配置中的固定占位回复。"""

    def __init__(self, reply: str) -> None:
        """初始化实例。"""
        self._reply = reply

    async def respond(self, request: ChatRequest) -> str:
        """respond：实现对话单元：占位回复与 M1 真实对话/记忆链路对应逻辑。

        Args:
            request: 标准化请求对象。（ChatRequest）

        Returns:
            str。
        """
        return self._reply


class ChatService:
    """M1 对话编排：检索 → 上下文 → LLM → 落库 → 日志 → 持久化后台任务。"""

    def __init__(
        self,
        *,
        llm: LlmClient,
        store: ChatContextStore,
        retriever: HybridMemoryRetriever,
        context_builder: MemoryContextBuilder,
        extractor: MemoryExtractor,
        query_rewriter: QueryRewriter | None,
        system_prompt: str,
        summary_prompt: str,
        chat_settings: ChatRuntimeSettings,
        memory_settings: MemorySettings,
        embedding_provider: EmbeddingProvider | None = None,
        graph_service: GraphContextProvider | None = None,
        tool_manager: ToolManager | None = None,
        tool_settings: ToolSettings | None = None,
        llm_unit: LlmService | None = None,
        reply_post_processor: ReplyPostProcessor | None = None,
        turn_persistence: TurnPersistenceService | None = None,
        tool_loop_coordinator: ToolLoopCoordinator | None = None,
    ) -> None:
        """初始化实例。"""
        self._llm_unit = llm_unit or LlmService(
            llm=llm, store=store, chat_settings=chat_settings
        )
        self._tool_settings = tool_settings or ToolSettings()
        self._chat_settings = chat_settings
        self._context = ContextPipeline(
            store=store,
            identity_store=store,
            cross_scope_store=store,
            retriever=retriever,
            context_builder=context_builder,
            query_rewriter=query_rewriter,
            embedding_provider=embedding_provider,
            graph_service=graph_service,
            chat_settings=chat_settings,
            memory_settings=memory_settings,
        )
        self._dialog = DialogBuilder(system_prompt)
        self._reply_post_processor = reply_post_processor or ReplyPostProcessor(
            llm_unit=self._llm_unit,
            chat_settings=chat_settings,
        )
        self._turn_persistence = turn_persistence or TurnPersistenceService(
            store=store,
            chat_settings=chat_settings,
        )
        self._tool_loop = tool_loop_coordinator or ToolLoopCoordinator(
            tool_manager=tool_manager,
            tool_settings=self._tool_settings,
            llm_unit=self._llm_unit,
        )
        memory_writeback = MemoryWritebackService(
            store=store,
            candidate_provider=self._context,
            extractor=extractor,
            llm_unit=self._llm_unit,
            embedding_provider=embedding_provider,
            graph_service=graph_service,
        )
        summary_update = SummaryUpdateService(
            store=store,
            llm_unit=self._llm_unit,
            memory_settings=memory_settings,
            summary_prompt=summary_prompt,
        )
        self._turn_job_processor = TurnJobProcessor(
            store=store,
            chat_settings=chat_settings,
            summary_update=summary_update,
            memory_writeback=memory_writeback,
        )

    async def respond(self, request: ChatRequest) -> str:
        """respond：实现对话单元：占位回复与 M1 真实对话/记忆链路对应逻辑。

        Args:
            request: 标准化请求对象。（ChatRequest）

        Returns:
            str。
        """
        try:
            scope = MemoryScope.parse(request.scope)
        except ValueError:
            logger.warning("chat request has invalid scope")
            return self._chat_settings.fallback_reply

        request_id = uuid4().hex
        identity = request.identity or ActorIdentity(
            platform="qq", user_id=request.user_id
        )
        set_request_id(request_id)
        emit_event(
            "chat.start",
            request_id=request_id,
            scope=str(scope),
            user_id=request.user_id,
            text_chars=len(request.text),
        )
        prepared = await self._context.build(scope, request.user_id, request.text)
        rewritten = prepared.rewritten
        if rewritten.usage is not None:
            await self._llm_unit.log_usage(
                request_id, scope, "rewrite", rewritten.usage, rewritten.latency_ms
            )
        bundle = prepared.bundle
        emit_event(
            "chat.retrieval",
            request_id=request_id,
            scope=str(scope),
            memory_count=len(bundle.memories),
            estimated_tokens=bundle.estimated_tokens,
            graph_injected=bool(prepared.graph_block),
        )
        tool_catalog = self._tool_loop.catalog(scope, request)
        messages = self._dialog.build(
            bundle.memory_block,
            bundle.recent_messages,
            request.text,
            prepared.graph_block,
            identity=identity,
            group_id=scope.id if scope.type == "group" else None,
            is_group=scope.type == "group",
            tool_catalog=tool_catalog,
            cross_scope_block=prepared.cross_scope_block,
            identity_block=prepared.identity_block,
        )
        recent_user_texts = [
            message.content
            for message in bundle.recent_messages[-2:]
            if message.role == "user" and message.content.strip()
        ]
        tool_query = "\n".join([*recent_user_texts, request.text])
        completion = await self._tool_loop.complete(
            messages=messages,
            scope=scope,
            request=request,
            request_id=request_id,
            query_text=tool_query,
        )
        response = completion.response
        latency_ms = completion.latency_ms
        chat_error_type = completion.error_type
        approval_ids = completion.approval_ids
        if response is None or not response.text.strip():
            await self._llm_unit.log_usage(
                request_id,
                scope,
                "chat",
                None,
                latency_ms,
                success=False,
                error_type=chat_error_type or "EmptyChatResponse",
            )
            return self._chat_settings.fallback_reply

        await self._llm_unit.log_usage(request_id, scope, "chat", response, latency_ms)
        emit_event(
            "chat.llm",
            request_id=request_id,
            scope=str(scope),
            model=getattr(response, "model", None),
            prompt_tokens=getattr(response, "prompt_tokens", None),
            completion_tokens=getattr(response, "completion_tokens", None),
            total_tokens=getattr(response, "total_tokens", None),
            approval_count=len(approval_ids),
            latency_ms=latency_ms,
        )
        reply_text = await self._reply_post_processor.process(
            text=response.text,
            approval_ids=approval_ids,
            request_id=request_id,
            scope=scope,
        )
        await self._turn_persistence.persist_and_enqueue(
            scope=scope,
            request=request,
            reply_text=reply_text,
            response=response,
            memory_ids=bundle.memory_ids,
            hits=bundle.memories,
            injected_tokens=bundle.estimated_tokens,
            request_id=request_id,
        )
        return reply_text

    async def run_pending_jobs(self, limit: int = 10) -> int:
        """领取并处理后台回合任务；运行期由 worker 反复调用，测试可直接 drain。"""
        return await self._turn_job_processor.run_pending_jobs(limit)

    async def wait_for_background_tasks(self, timeout: float | None = None) -> int:
        """测试/运维辅助：持续领取并处理当前可运行的任务，直到队列暂时为空。"""
        return await self._turn_job_processor.wait_until_idle(timeout)

    async def aclose(self) -> None:
        """aclose：实现对话单元：占位回复与 M1 真实对话/记忆链路对应逻辑。

        Returns:
            None。
        """
        return None
