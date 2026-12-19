#!/usr/bin/env python3
# Inari · 对话单元：占位回复与 M1 真实对话/记忆链路
# 文件：system/units/ChatUnit/service.py
# 版本：随 Inari 仓库统一管理
# 依赖：asyncio, core.context.memory_builder, core.context.pipeline, core.dialog.builder, core.dialog.style_guard, core.tool_calling.runner, logging, ports.chat, ports.embedding, ports.graph, ports.llm 等
# 联动：被 composition.bootstrap, composition.runtime, tests.integration.test_chat_flow, tests.unit.test_m0_core 导入
# 层级：L2 — 业务单元
"""对话单元：占位回复与 M1 真实对话/记忆链路。"""

from __future__ import annotations

import asyncio
from typing import Any
import logging
import time
from uuid import uuid4

from core.context.memory_builder import MemoryContextBuilder, estimate_tokens
from core.context.pipeline import ContextPipeline
from core.dialog.builder import DialogBuilder
from core.dialog.style_guard import StyleGuard
from core.utils.text import normalize_display_name
from core.tool_calling.runner import run_tool_loop
from ports.chat import ActorIdentity, ChatRequest
from ports.embedding import EmbeddingProvider
from ports.graph import GraphContextProvider
from ports.llm import LlmClient, LlmMessage, LlmResponse, LlmToolSpec
from ports.memory import (
    MemoryRecord,
    MemoryScope,
    MemoryStore,
    StoredMessage,
    TurnJob,
)
from shared.chat_settings import ChatRuntimeSettings
from shared.memory_settings import MemorySettings
from shared.tool_settings import ToolSettings
from shared.observability import emit_event, set_request_id
from ports.tools import ToolContext, ToolManager, ToolResult
from units.MemoryUnit.extraction import (
    ExtractionResult,
    MemoryExtractor,
    is_explicit_remember,
)
from units.MemoryUnit.query_rewrite import QueryRewriter, RewrittenQuery
from units.MemoryUnit.retrieval import HybridMemoryRetriever
from units.LlmUnit.service import LlmService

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
        store: MemoryStore,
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
    ) -> None:
        """初始化实例。"""
        self._llm_unit = llm_unit or LlmService(
            llm=llm, store=store, chat_settings=chat_settings
        )
        self._embedding_provider = embedding_provider
        self._graph_service = graph_service
        self._tool_manager = tool_manager
        self._tool_settings = tool_settings or ToolSettings()
        self._store = store
        self._extractor = extractor
        self._summary_prompt = summary_prompt
        self._chat_settings = chat_settings
        self._memory_settings = memory_settings
        self._context = ContextPipeline(
            store=store,
            retriever=retriever,
            context_builder=context_builder,
            query_rewriter=query_rewriter,
            embedding_provider=embedding_provider,
            graph_service=graph_service,
            chat_settings=chat_settings,
            memory_settings=memory_settings,
        )
        self._dialog = DialogBuilder(system_prompt)
        self._style_guard = StyleGuard()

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
        tool_catalog = ""
        if (
            self._tool_settings.enabled
            and self._tool_manager is not None
            and self._tool_settings.two_level_enabled
        ):
            try:
                tool_catalog = self._tool_manager.tool_catalog(
                    scope=scope,
                    is_admin=request.is_admin,
                    user_id=request.user_id,
                )
            except Exception as exc:  # noqa: BLE001 - catalog failure falls back to normal tools
                logger.warning("tool catalog build failed: %s", type(exc).__name__)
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
        tool_specs = self._available_tool_specs(scope, request, query_text=tool_query)
        approval_ids: list[str] = []
        if tool_specs:
            loop_started = time.perf_counter()
            try:
                (
                    response,
                    latency_ms,
                    chat_error_type,
                    approval_ids,
                ) = await asyncio.wait_for(
                    self._chat_with_tools(
                        messages,
                        tool_specs,
                        scope,
                        request,
                        request_id,
                    ),
                    timeout=self._tool_settings.total_timeout_seconds,
                )
            except asyncio.TimeoutError:
                response = None
                latency_ms = int((time.perf_counter() - loop_started) * 1000)
                chat_error_type = "ToolLoopTimeout"
                approval_ids = []
            except Exception as exc:  # noqa: BLE001 - tool loop failure falls back
                logger.warning("tool loop failed: %s", type(exc).__name__)
                response = None
                latency_ms = int((time.perf_counter() - loop_started) * 1000)
                chat_error_type = type(exc).__name__
                approval_ids = []
        else:
            response, latency_ms, chat_error_type = await self._llm_unit.complete_chat(messages)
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
        reply_text = response.text.strip()
        if self._chat_settings.style_guard_enabled:
            guard = self._style_guard.clean(reply_text)
            initial_flags = list(guard.flags)
            reply_text = guard.text
            if self._chat_settings.style_rewrite_enabled and guard.needs_rewrite:
                rewrite_response, rewrite_latency, rewrite_error = (
                    await self._llm_unit.rewrite_style(reply_text)
                )
                if rewrite_response is not None and rewrite_response.text.strip():
                    await self._llm_unit.log_usage(
                        request_id,
                        scope,
                        "style_rewrite",
                        rewrite_response,
                        rewrite_latency,
                    )
                    final_guard = self._style_guard.clean(rewrite_response.text.strip())
                    reply_text = final_guard.text
                else:
                    await self._llm_unit.log_usage(
                        request_id,
                        scope,
                        "style_rewrite",
                        None,
                        rewrite_latency,
                        success=False,
                        error_type=rewrite_error or "EmptyStyleRewrite",
                    )
            emit_event(
                "style.guard",
                request_id=request_id,
                scope=str(scope),
                flags=initial_flags,
                remaining_flags=list(self._style_guard.clean(reply_text).flags),
                changed=reply_text != response.text.strip(),
            )
        if approval_ids:
            unique_approvals = list(dict.fromkeys(approval_ids))
            hints = "；".join(
                f"/approve {approval_id} 或 /deny {approval_id}"
                for approval_id in unique_approvals[:3]
            )
            reply_text = f"{reply_text}\n\n工具调用待管理员审批：{hints}"
        user_record, assistant_record = await self._safe_persist_turn(
            scope, request, reply_text, response, bundle.memory_ids, request_id
        )
        await self._safe_log_retrieval(
            scope, request.text, bundle.estimated_tokens, bundle.memories, response, request_id
        )
        if user_record is not None and assistant_record is not None:
            emit_event(
                "chat.persisted",
                request_id=request_id,
                scope=str(scope),
                user_message_id=user_record.id,
                assistant_message_id=assistant_record.id,
            )
            await self._safe_enqueue_turn_job(
                scope, request, user_record, assistant_record, request_id
            )
            emit_event(
                "chat.enqueued",
                request_id=request_id,
                scope=str(scope),
            )
        return reply_text

    def _available_tool_specs(
        self,
        scope: MemoryScope,
        request: ChatRequest,
        *,
        query_text: str | None = None,
    ) -> list[LlmToolSpec]:
        """_available_tool_specs：对话单元：占位回复与 M1 真实对话/记忆链路的内部辅助操作。

        Args:
            scope: 记忆作用域。（MemoryScope）
            request: 标准化请求对象。（ChatRequest）
            query_text: 参数。（str | None）

        Returns:
            list[LlmToolSpec]。
        """
        if not self._tool_settings.enabled or self._tool_manager is None:
            return []
        try:
            return self._tool_manager.list_tool_specs(
                scope=scope,
                is_admin=request.is_admin,
                user_id=request.user_id,
                query=query_text or request.text,
            )
        except Exception as exc:  # noqa: BLE001 - tools degrade to plain chat
            logger.warning("tool listing failed: %s", type(exc).__name__)
            return []

    async def _chat_with_tools(
        self,
        messages: list[LlmMessage],
        tool_specs: list[LlmToolSpec],
        scope: MemoryScope,
        request: ChatRequest,
        request_id: str,
    ) -> tuple[LlmResponse | None, int, str | None, list[str]]:
        """_chat_with_tools：对话单元：占位回复与 M1 真实对话/记忆链路的内部辅助操作。

        Args:
            messages: 消息列表。（list[LlmMessage]）
            tool_specs: 参数。（list[LlmToolSpec]）
            scope: 记忆作用域。（MemoryScope）
            request: 标准化请求对象。（ChatRequest）
            request_id: 参数。（str）

        Returns:
            tuple[LlmResponse | None, int, str | None, list[str]]。
        """
        return await run_tool_loop(
            messages=messages,
            tool_specs=tool_specs,
            scope=scope,
            request=request,
            request_id=request_id,
            tool_manager=self._tool_manager,
            tool_settings=self._tool_settings,
            complete_with_retry=self._llm_unit.complete_chat,
            log_usage=self._llm_unit.log_usage,
        )

    async def _safe_add_message(
        self,
        *,
        scope: MemoryScope,
        request: ChatRequest,
        role: str,
        content: str,
        source_msg_id: int | None,
        token_count: int | None,
        metadata: dict,
        reasoning_content: str | None = None,
    ) -> StoredMessage | None:
        """_safe_add_message：对话单元：占位回复与 M1 真实对话/记忆链路的内部辅助操作。

        Args:
            scope: 记忆作用域。（MemoryScope）
            request: 标准化请求对象。（ChatRequest）
            role: 参数。（str）
            content: 参数。（str）
            source_msg_id: 参数。（int | None）
            token_count: 参数。（int | None）
            metadata: 参数。（dict）
            reasoning_content: 参数。（str | None）

        Returns:
            StoredMessage | None。
        """
        try:
            return await self._store.add_message(
                scope=scope,
                user_id=request.user_id,
                role=role,
                content=content,
                source_msg_id=source_msg_id,
                token_count=token_count,
                metadata=metadata,
                reasoning_content=reasoning_content,
            )
        except Exception as exc:  # noqa: BLE001 - memory layer failure must not break chat
            logger.warning("message persistence failed: %s", type(exc).__name__)
            return None

    async def _safe_persist_turn(
        self,
        scope: MemoryScope,
        request: ChatRequest,
        reply_text: str,
        response: LlmResponse,
        memory_ids: tuple,
        request_id: str,
    ) -> tuple[StoredMessage | None, StoredMessage | None]:
        """_safe_persist_turn：对话单元：占位回复与 M1 真实对话/记忆链路的内部辅助操作。

        Args:
            scope: 记忆作用域。（MemoryScope）
            request: 标准化请求对象。（ChatRequest）
            reply_text: 参数。（str）
            response: 模型响应。（LlmResponse）
            memory_ids: 参数。（tuple）
            request_id: 参数。（str）

        Returns:
            tuple[StoredMessage | None, StoredMessage | None]。
        """
        user_metadata: dict[str, Any] = {
            "request_id": request_id,
            "memory_ids": [str(memory_id) for memory_id in memory_ids],
        }
        identity = request.identity
        if identity is not None:
            display_name = normalize_display_name(identity.display_name)
            if display_name:
                user_metadata["display_name"] = display_name
        user_record = await self._safe_add_message(
            scope=scope,
            request=request,
            role="user",
            content=request.text,
            source_msg_id=request.source_msg_id,
            token_count=estimate_tokens(request.text),
            metadata=user_metadata,
            reasoning_content=None,
        )
        assistant_record = await self._safe_add_message(
            scope=scope,
            request=request,
            role="assistant",
            content=reply_text,
            source_msg_id=None,
            token_count=response.completion_tokens,
            metadata={
                "request_id": request_id,
                "model": response.model,
                "prompt_tokens": response.prompt_tokens,
                "completion_tokens": response.completion_tokens,
                "total_tokens": response.total_tokens,
                "reasoning_tokens": response.reasoning_tokens,
                "memory_ids": [str(memory_id) for memory_id in memory_ids],
            },
            reasoning_content=response.reasoning_content,
        )
        return user_record, assistant_record

    async def _safe_log_retrieval(
        self,
        scope: MemoryScope,
        query_text: str,
        injected_tokens: int,
        hits,
        response: LlmResponse,
        request_id: str,
    ) -> None:
        """_safe_log_retrieval：对话单元：占位回复与 M1 真实对话/记忆链路的内部辅助操作。

        Args:
            scope: 记忆作用域。（MemoryScope）
            query_text: 参数。（str）
            injected_tokens: 参数。（int）
            hits: 参数。
            response: 模型响应。（LlmResponse）
            request_id: 参数。（str）

        Returns:
            None。
        """
        scores = {
            str(hit.memory.id): {
                "score": hit.score,
                "sources": list(hit.sources),
                "kind": hit.memory.kind,
            }
            for hit in hits
        }
        scores["_llm"] = {
            "model": response.model,
            "prompt_tokens": response.prompt_tokens,
            "completion_tokens": response.completion_tokens,
            "reasoning_tokens": response.reasoning_tokens,
        }
        try:
            await self._store.log_retrieval(
                scope=scope,
                query_text=query_text,
                memory_ids=[hit.memory.id for hit in hits],
                scores=scores,
                injected_tokens=injected_tokens,
                request_id=request_id,
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("retrieval logging failed: %s", type(exc).__name__)

    async def _safe_enqueue_turn_job(
        self,
        scope: MemoryScope,
        request: ChatRequest,
        user_record: StoredMessage,
        assistant_record: StoredMessage,
        request_id: str,
    ) -> None:
        """_safe_enqueue_turn_job：对话单元：占位回复与 M1 真实对话/记忆链路的内部辅助操作。

        Args:
            scope: 记忆作用域。（MemoryScope）
            request: 标准化请求对象。（ChatRequest）
            user_record: 参数。（StoredMessage）
            assistant_record: 参数。（StoredMessage）
            request_id: 参数。（str）

        Returns:
            None。
        """
        try:
            await self._store.enqueue_turn_job(
                scope=scope,
                user_id=request.user_id,
                user_message_id=user_record.id,
                assistant_message_id=assistant_record.id,
                request_id=request_id,
                max_attempts=self._chat_settings.extraction_max_attempts,
            )
        except Exception as exc:  # noqa: BLE001 - chat reply already persisted
            logger.warning("turn job enqueue failed: %s", type(exc).__name__)

    async def run_pending_jobs(self, limit: int = 10) -> int:
        """领取并处理后台回合任务；运行期由 worker 反复调用，测试可直接 drain。"""

        processed = 0
        for _ in range(max(0, limit)):
            job = await self._store.claim_turn_job()
            if job is None:
                break
            processed += 1
            try:
                await self._process_turn_job(job)
            except Exception as exc:  # noqa: BLE001 - record and retry later
                logger.warning(
                    "turn job %d failed (%s) attempts=%d/%d",
                    job.id,
                    type(exc).__name__,
                    job.attempts + 1,
                    job.max_attempts,
                )
                base = self._chat_settings.extraction_retry_base_seconds
                delay = min(base * (2 ** job.attempts), 600) if base > 0 else 0
                try:
                    await self._store.fail_turn_job(job.id, type(exc).__name__, delay)
                except Exception as mark_exc:  # noqa: BLE001
                    logger.warning(
                        "turn job failure record failed: %s", type(mark_exc).__name__
                    )
            else:
                try:
                    await self._store.mark_turn_job_done(job.id)
                except Exception as mark_exc:  # noqa: BLE001
                    logger.warning(
                        "turn job done mark failed: %s", type(mark_exc).__name__
                    )
        return processed

    async def _process_turn_job(self, job: TurnJob) -> None:
        """_process_turn_job：对话单元：占位回复与 M1 真实对话/记忆链路的内部辅助操作。

        Args:
            job: 参数。（TurnJob）

        Returns:
            None。
        """
        messages = await self._store.get_messages_by_ids(
            job.scope, [job.user_message_id, job.assistant_message_id]
        )
        by_id = {message.id: message for message in messages}
        user_message = by_id.get(job.user_message_id)
        assistant_message = by_id.get(job.assistant_message_id)
        if user_message is None or assistant_message is None:
            raise RuntimeError("turn messages missing")

        try:
            await self._maybe_update_summary(job.scope, job.request_id)
        except Exception as exc:  # noqa: BLE001 - summary is best-effort fallback
            logger.warning("summary update failed: %s", type(exc).__name__)

        await self._extract_and_store(job, user_message, assistant_message)

    async def _maybe_update_summary(
        self, scope: MemoryScope, request_id: str | None
    ) -> None:
        """_maybe_update_summary：对话单元：占位回复与 M1 真实对话/记忆链路的内部辅助操作。

        Args:
            scope: 记忆作用域。（MemoryScope）
            request_id: 参数。（str | None）

        Returns:
            None。
        """
        if not self._memory_settings.summary_enabled:
            return
        existing = await self._store.get_summary_record(scope)
        after_id = existing.through_message_id if existing is not None else None
        new_messages = await self._store.messages_after(scope, after_id, limit=30)
        new_messages = [
            message for message in new_messages if message.role in ("user", "assistant")
        ]
        if len(new_messages) < self._memory_settings.summary_every_messages:
            return

        prior = existing.content if existing is not None else "（无）"
        dialogue = "\n".join(
            f"[{message.role}] {message.content}" for message in new_messages
        )
        content = (
            "<existing_summary>\n"
            + prior
            + "\n</existing_summary>\n\n<new_messages>\n"
            + dialogue
            + "\n</new_messages>"
        )
        messages = [
            LlmMessage(role="system", content=self._summary_prompt),
            LlmMessage(role="user", content=content),
        ]
        response, latency_ms, utility_error = await self._llm_unit.complete_utility(
            messages, temperature=0.2
        )
        await self._llm_unit.log_usage(
            request_id,
            scope,
            "summary",
            response,
            latency_ms,
            success=response is not None,
            error_type=utility_error,
        )
        if response is None:
            logger.warning("summary model call failed")
            return
        text = response.text.strip()
        if not text:
            logger.warning("summary model returned empty text")
            return
        await self._store.upsert_summary(
            scope,
            text,
            token_count=estimate_tokens(text),
            through_message_id=new_messages[-1].id,
        )
        logger.info(
            "rolling summary updated for %s through_message=%d",
            scope,
            new_messages[-1].id,
        )

    async def _extract_and_store(
        self,
        job: TurnJob,
        user_message: StoredMessage,
        assistant_message: StoredMessage,
    ) -> None:
        """_extract_and_store：对话单元：占位回复与 M1 真实对话/记忆链路的内部辅助操作。

        Args:
            job: 参数。（TurnJob）
            user_message: 参数。（StoredMessage）
            assistant_message: 参数。（StoredMessage）

        Returns:
            None。
        """
        existing_candidates = await self._context.candidate_memories(
            job.scope,
            user_message.content,
            subject_user_id=job.user_id if job.scope.type == "group" else None,
        )
        explicit = is_explicit_remember(user_message.content)
        started = time.perf_counter()
        try:
            result: ExtractionResult = await self._extractor.extract(
                scope=job.scope,
                user_id=job.user_id,
                user_text=user_message.content,
                assistant_text=assistant_message.content,
                existing_memories=existing_candidates,
                explicit=explicit,
            )
        except Exception as exc:  # noqa: BLE001 - job queue will retry
            latency_ms = int((time.perf_counter() - started) * 1000)
            await self._llm_unit.log_usage(
                job.request_id,
                job.scope,
                "extract",
                None,
                latency_ms,
                success=False,
                error_type=type(exc).__name__,
            )
            raise
        await self._llm_unit.log_usage(
            job.request_id, job.scope, "extract", result.usage, result.latency_ms
        )

        items = result.memories
        embeddings: list[list[float] | None] = [None for _ in items]
        if items and self._embedding_provider is not None:
            try:
                vectors = await self._embedding_provider.embed(
                    [item.content for item in items]
                )
                if len(vectors) == len(items):
                    embeddings = list(vectors)
                else:
                    logger.warning("memory embedding count mismatch; storing without vectors")
            except Exception as exc:  # noqa: BLE001 - keyword path still works
                logger.warning(
                    "memory embedding failed; storing without vectors: %s",
                    type(exc).__name__,
                )

        stored = 0
        updated = 0
        superseded = 0
        target_records: list[MemoryRecord] = []
        for item, embedding in zip(items, embeddings):
            existing = await self._store.find_exact_memory(
                job.scope,
                item.content,
                subject_user_id=job.user_id if job.scope.type == "group" else None,
            )
            if existing is not None:
                target_id = existing.id
                target_records.append(existing)
                if explicit:
                    boost = getattr(self._store, "boost_memory", None)
                    if boost is not None:
                        await boost(
                            job.scope,
                            existing.id,
                            confidence=item.confidence,
                            importance=item.importance,
                            metadata={"explicit": True},
                        )
                if (
                    embedding is not None
                    and existing.embedding_dim is None
                    and self._embedding_provider is not None
                ):
                    if await self._store.update_memory_embedding(
                        job.scope,
                        existing.id,
                        embedding,
                        self._embedding_provider.model,
                    ):
                        updated += 1
            else:
                embedding_model = None
                if embedding is not None and self._embedding_provider is not None:
                    embedding_model = self._embedding_provider.model
                record = await self._store.add_memory(
                    scope=job.scope,
                    content=item.content,
                    kind=item.kind,
                    subject_user_id=(
                        None
                        if job.scope.type == "group" and item.shared
                        else job.user_id
                    ),
                    importance=item.importance,
                    confidence=item.confidence,
                    embedding=embedding,
                    embedding_model=embedding_model,
                    source_message_ids=[user_message.id, assistant_message.id],
                    metadata={
                        "extracted": "llm",
                        "explicit": item.explicit,
                        "shared": bool(item.shared),
                        "supersedes": [str(memory_id) for memory_id in item.supersedes],
                    },
                    reasoning_content=item.reasoning_content,
                )
                target_id = record.id
                target_records.append(record)
                stored += 1
            for old_id in item.supersedes:
                if old_id == target_id:
                    continue
                if await self._store.supersede_memory(job.scope, old_id, target_id):
                    superseded += 1

        if stored or updated or superseded:
            logger.info(
                "memory extraction stored=%d updated_embedding=%d superseded=%d for %s",
                stored,
                updated,
                superseded,
                job.scope,
            )

        emit_event(
            "memory.extract",
            request_id=job.request_id,
            scope=str(job.scope),
            stored=stored,
            updated_embedding=updated,
            superseded=superseded,
            explicit=explicit,
        )
        if self._graph_service is not None and target_records:
            await self._graph_service.enqueue_memories(
                scope=job.scope,
                user_id=job.user_id,
                memories=target_records,
                request_id=job.request_id,
            )

    async def wait_for_background_tasks(self, timeout: float | None = None) -> int:
        """测试/运维辅助：持续领取并处理当前可运行的任务，直到队列暂时为空。"""

        async def _drain() -> int:
            total = 0
            while True:
                processed = await self.run_pending_jobs(limit=20)
                total += processed
                if processed == 0:
                    return total

        if timeout is None:
            return await _drain()
        return await asyncio.wait_for(_drain(), timeout)

    async def aclose(self) -> None:
        """aclose：实现对话单元：占位回复与 M1 真实对话/记忆链路对应逻辑。

        Returns:
            None。
        """
        return None
