"""LLM 应用单元：聊天调用、重试、utility 调用与 usage 记录。"""

from __future__ import annotations

import asyncio
import logging
import time

from ports.llm import LlmClient, LlmMessage, LlmResponse, LlmToolSpec
from ports.memory import LlmUsageRecord, MemoryScope, MemoryStore
from shared.chat_settings import ChatRuntimeSettings

logger = logging.getLogger(__name__)


class LlmService:
    def __init__(
        self,
        *,
        llm: LlmClient,
        store: MemoryStore,
        chat_settings: ChatRuntimeSettings,
    ) -> None:
        self._llm = llm
        self._store = store
        self._chat_settings = chat_settings

    async def complete_chat(
        self,
        messages: list[LlmMessage],
        *,
        tools: list[LlmToolSpec] | None = None,
    ) -> tuple[LlmResponse | None, int, str | None]:
        attempts = self._chat_settings.retry_attempts
        started = time.perf_counter()
        last_error_type: str | None = None
        for attempt in range(1, attempts + 1):
            try:
                kwargs: dict[str, object] = {
                    "model_role": "chat",
                    "temperature": self._chat_settings.temperature,
                }
                if tools is not None:
                    kwargs["tools"] = list(tools)
                response = await self._llm.chat(messages, **kwargs)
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
        started = time.perf_counter()
        try:
            response = await self._llm.chat(
                messages, model_role="utility", temperature=temperature
            )
            return response, int((time.perf_counter() - started) * 1000), None
        except Exception as exc:  # noqa: BLE001
            logger.warning("utility LLM call failed: %s", type(exc).__name__)
            return None, int((time.perf_counter() - started) * 1000), type(exc).__name__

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
