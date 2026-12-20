#!/usr/bin/env python3
# Inari · 对话回合持久化：消息、检索日志与后台任务入队
# 文件：system/units/ChatUnit/turn_persistence.py
# 版本：随 Inari 仓库统一管理
# 依赖：core.context.memory_builder, core.utils.text, ports.chat, ports.llm, ports.memory, shared.chat_settings, shared.observability
# 联动：被 composition.runtime, units.ChatUnit.service 导入
# 层级：L2 — 业务单元
"""对话回合持久化：消息、检索日志与后台任务入队。"""

from __future__ import annotations

from collections.abc import Sequence
import logging
from typing import Any
from uuid import UUID

from core.context.memory_builder import estimate_tokens
from core.utils.text import normalize_display_name
from ports.chat import ChatRequest
from ports.llm import LlmResponse
from ports.memory import HybridMemoryHit, MemoryScope, MemoryStore, StoredMessage
from shared.chat_settings import ChatRuntimeSettings
from shared.observability import emit_event

logger = logging.getLogger(__name__)


class TurnPersistenceService:
    """以不阻断在线回复的方式持久化完整对话回合。"""

    def __init__(
        self,
        *,
        store: MemoryStore,
        chat_settings: ChatRuntimeSettings,
    ) -> None:
        self._store = store
        self._chat_settings = chat_settings

    async def persist_and_enqueue(
        self,
        *,
        scope: MemoryScope,
        request: ChatRequest,
        reply_text: str,
        response: LlmResponse,
        memory_ids: Sequence[UUID],
        hits: Sequence[HybridMemoryHit],
        injected_tokens: int,
        request_id: str,
    ) -> tuple[StoredMessage | None, StoredMessage | None]:
        """写入两端消息、检索日志，并在完整写入后创建后台任务。"""

        user_record, assistant_record = await self._persist_turn(
            scope=scope,
            request=request,
            reply_text=reply_text,
            response=response,
            memory_ids=memory_ids,
            request_id=request_id,
        )
        await self._log_retrieval(
            scope=scope,
            query_text=request.text,
            injected_tokens=injected_tokens,
            hits=hits,
            response=response,
            request_id=request_id,
        )
        if user_record is not None and assistant_record is not None:
            emit_event(
                "chat.persisted",
                request_id=request_id,
                scope=str(scope),
                user_message_id=user_record.id,
                assistant_message_id=assistant_record.id,
            )
            await self._enqueue_turn_job(
                scope=scope,
                request=request,
                user_record=user_record,
                assistant_record=assistant_record,
                request_id=request_id,
            )
            emit_event(
                "chat.enqueued",
                request_id=request_id,
                scope=str(scope),
            )
        return user_record, assistant_record

    async def _add_message(
        self,
        *,
        scope: MemoryScope,
        request: ChatRequest,
        role: str,
        content: str,
        source_msg_id: int | None,
        token_count: int | None,
        metadata: dict[str, Any],
        reasoning_content: str | None = None,
    ) -> StoredMessage | None:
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
        except Exception as exc:  # noqa: BLE001 - persistence must not break chat
            logger.warning("message persistence failed: %s", type(exc).__name__)
            return None

    async def _persist_turn(
        self,
        *,
        scope: MemoryScope,
        request: ChatRequest,
        reply_text: str,
        response: LlmResponse,
        memory_ids: Sequence[UUID],
        request_id: str,
    ) -> tuple[StoredMessage | None, StoredMessage | None]:
        serialized_memory_ids = [str(memory_id) for memory_id in memory_ids]
        user_metadata: dict[str, Any] = {
            "request_id": request_id,
            "memory_ids": serialized_memory_ids,
        }
        identity = request.identity
        if identity is not None:
            display_name = normalize_display_name(identity.display_name)
            if display_name:
                user_metadata["display_name"] = display_name
        user_record = await self._add_message(
            scope=scope,
            request=request,
            role="user",
            content=request.text,
            source_msg_id=request.source_msg_id,
            token_count=estimate_tokens(request.text),
            metadata=user_metadata,
        )
        assistant_record = await self._add_message(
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
                "memory_ids": serialized_memory_ids,
            },
            reasoning_content=response.reasoning_content,
        )
        return user_record, assistant_record

    async def _log_retrieval(
        self,
        *,
        scope: MemoryScope,
        query_text: str,
        injected_tokens: int,
        hits: Sequence[HybridMemoryHit],
        response: LlmResponse,
        request_id: str,
    ) -> None:
        scores: dict[str, Any] = {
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
        except Exception as exc:  # noqa: BLE001 - logging must not break chat
            logger.warning("retrieval logging failed: %s", type(exc).__name__)

    async def _enqueue_turn_job(
        self,
        *,
        scope: MemoryScope,
        request: ChatRequest,
        user_record: StoredMessage,
        assistant_record: StoredMessage,
        request_id: str,
    ) -> None:
        try:
            await self._store.enqueue_turn_job(
                scope=scope,
                user_id=request.user_id,
                user_message_id=user_record.id,
                assistant_message_id=assistant_record.id,
                request_id=request_id,
                max_attempts=self._chat_settings.extraction_max_attempts,
            )
        except Exception as exc:  # noqa: BLE001 - chat reply is already persisted
            logger.warning("turn job enqueue failed: %s", type(exc).__name__)
