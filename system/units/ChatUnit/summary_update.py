#!/usr/bin/env python3
# Inari · 滚动摘要更新服务
# 文件：system/units/ChatUnit/summary_update.py
# 版本：随 Inari 仓库统一管理
# 依赖：core.context.memory_builder, ports.llm, ports.memory, shared.memory_settings, units.LlmUnit.service
# 联动：被 units.ChatUnit.service, units.ChatUnit.turn_job_processor 导入
# 层级：L2 — 业务单元
"""滚动摘要更新服务。"""

from __future__ import annotations

import logging

from core.context.memory_builder import estimate_tokens
from ports.llm import LlmMessage
from ports.memory import MemoryScope, MemoryStore
from shared.memory_settings import MemorySettings
from units.LlmUnit.service import LlmService

logger = logging.getLogger(__name__)


class SummaryUpdateService:
    """根据摘要水位线和新消息更新会话滚动摘要。"""

    def __init__(
        self,
        *,
        store: MemoryStore,
        llm_unit: LlmService,
        memory_settings: MemorySettings,
        summary_prompt: str,
    ) -> None:
        self._store = store
        self._llm_unit = llm_unit
        self._memory_settings = memory_settings
        self._summary_prompt = summary_prompt

    async def update(self, scope: MemoryScope, request_id: str | None) -> None:
        """达到消息阈值时生成并持久化下一版摘要。"""

        if not self._memory_settings.summary_enabled:
            return
        existing = await self._store.get_summary_record(scope)
        after_id = existing.through_message_id if existing is not None else None
        new_messages = await self._store.messages_after(scope, after_id, limit=30)
        new_messages = [
            message
            for message in new_messages
            if message.role in ("user", "assistant")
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
        response, latency_ms, utility_error = await self._llm_unit.complete_utility(
            [
                LlmMessage(role="system", content=self._summary_prompt),
                LlmMessage(role="user", content=content),
            ],
            temperature=0.2,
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
