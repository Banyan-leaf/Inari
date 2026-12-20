#!/usr/bin/env python3
# Inari · LLM 应用单元：聊天调用、重试、utility 调用与 usage 记录
# 文件：system/units/LlmUnit/service.py
# 版本：随 Inari 仓库统一管理
# 依赖：asyncio, core.dialog.style_guard, logging, ports.llm, ports.memory, shared.chat_settings, time
# 联动：被 composition.runtime, tests.unit.test_llm_unit, units.ChatUnit.service 导入
# 层级：L2 — 业务单元
"""LLM 应用单元：聊天调用、重试、utility 调用与 usage 记录。"""

from __future__ import annotations

import asyncio
import logging
import time

from core.dialog.style_guard import STYLE_REWRITE_PROMPT
from ports.llm import LlmClient, LlmMessage, LlmResponse, LlmToolSpec
from ports.memory import LlmUsageRecord, MemoryScope, UsageLogStore
from shared.chat_settings import ChatRuntimeSettings

logger = logging.getLogger(__name__)


# ============================================================================
# 1. 主要实现
# ============================================================================
class LlmService:
    """LlmService：LLM 应用单元：聊天调用、重试、utility 调用与 usage 记录。"""
    def __init__(
        self,
        *,
        llm: LlmClient,
        store: UsageLogStore,
        chat_settings: ChatRuntimeSettings,
    ) -> None:
        """初始化实例。"""
        self._llm = llm
        self._store = store
        self._chat_settings = chat_settings

    async def complete_chat(
        self,
        messages: list[LlmMessage],
        *,
        tools: list[LlmToolSpec] | None = None,
    ) -> tuple[LlmResponse | None, int, str | None]:
        """complete_chat：实现LLM 应用单元：聊天调用、重试、utility 调用与 usage 记录对应逻辑。

        Args:
            messages: 消息列表。（list[LlmMessage]）
            tools: 工具列表。（list[LlmToolSpec] | None）

        Returns:
            tuple[LlmResponse | None, int, str | None]。
        """
        attempts = self._chat_settings.retry_attempts
        started = time.perf_counter()
        last_error_type: str | None = None
        for attempt in range(1, attempts + 1):
            try:
                if tools is None:
                    response = await self._llm.chat(
                        messages,
                        model_role="chat",
                        temperature=self._chat_settings.temperature,
                    )
                else:
                    response = await self._llm.chat(
                        messages,
                        model_role="chat",
                        temperature=self._chat_settings.temperature,
                        tools=list(tools),
                    )
                latency_ms = int((time.perf_counter() - started) * 1000)
                return response, latency_ms, None
            except Exception as exc:  # noqa: BLE001 - client errors become fallback reply
                last_error_type = type(exc).__name__
                logger.warning("chat LLM attempt %d/%d failed: %s", attempt, attempts, exc)
                if attempt < attempts:
                    await asyncio.sleep(min(0.5 * attempt, 1.5))
        latency_ms = int((time.perf_counter() - started) * 1000)
        return None, latency_ms, last_error_type

    async def complete_utility(
        self,
        messages: list[LlmMessage],
        *,
        temperature: float = 0.2,
    ) -> tuple[LlmResponse | None, int, str | None]:
        """complete_utility：实现LLM 应用单元：聊天调用、重试、utility 调用与 usage 记录对应逻辑。

        Args:
            messages: 消息列表。（list[LlmMessage]）
            temperature: 参数。（float）

        Returns:
            tuple[LlmResponse | None, int, str | None]。
        """
        started = time.perf_counter()
        try:
            response = await self._llm.chat(
                messages, model_role="utility", temperature=temperature
            )
            return response, int((time.perf_counter() - started) * 1000), None
        except Exception as exc:  # noqa: BLE001
            logger.warning("utility LLM call failed: %s", type(exc).__name__)
            return None, int((time.perf_counter() - started) * 1000), type(exc).__name__

    async def rewrite_style(
        self, text: str
    ) -> tuple[LlmResponse | None, int, str | None]:
        """rewrite_style：实现LLM 应用单元：聊天调用、重试、utility 调用与 usage 记录对应逻辑。

        Args:
            text: 文本内容。（str）

        Returns:
            tuple[LlmResponse | None, int, str | None]。
        """
        messages = [
            LlmMessage(role="system", content=STYLE_REWRITE_PROMPT),
            LlmMessage(role="user", content=f"<draft>\n{text}\n</draft>"),
        ]
        response, latency_ms, error_type = await self.complete_utility(
            messages, temperature=0.0
        )
        if response is None or not response.text.strip():
            return None, latency_ms, error_type or "EmptyStyleRewrite"
        return response, latency_ms, None

    async def log_usage(
        self,
        request_id: str | None,
        scope: MemoryScope,
        stage: str,
        response: LlmResponse | None,
        latency_ms: int,
        *,
        success: bool = True,
        error_type: str | None = None,
    ) -> None:
        """log_usage：实现LLM 应用单元：聊天调用、重试、utility 调用与 usage 记录对应逻辑。

        Args:
            request_id: 参数。（str | None）
            scope: 记忆作用域。（MemoryScope）
            stage: 参数。（str）
            response: 模型响应。（LlmResponse | None）
            latency_ms: 参数。（int）
            success: 参数。（bool）
            error_type: 参数。（str | None）

        Returns:
            None。
        """
        record = LlmUsageRecord(
            request_id=request_id,
            scope=scope,
            stage=stage,
            model=response.model if response is not None else "",
            prompt_tokens=response.prompt_tokens if response is not None else 0,
            completion_tokens=response.completion_tokens if response is not None else 0,
            reasoning_tokens=response.reasoning_tokens if response is not None else 0,
            total_tokens=response.total_tokens if response is not None else 0,
            latency_ms=latency_ms,
            success=success,
            error_type=error_type,
        )
        try:
            await self._store.log_llm_usage(record)
        except Exception as exc:  # noqa: BLE001
            logger.warning("llm usage logging failed: %s", type(exc).__name__)
