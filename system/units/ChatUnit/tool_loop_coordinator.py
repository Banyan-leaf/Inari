#!/usr/bin/env python3
# Inari · Chat 在线工具目录、选择与循环协调器
# 文件：system/units/ChatUnit/tool_loop_coordinator.py
# 版本：随 Inari 仓库统一管理
# 依赖：asyncio, core.tool_calling.runner, ports.chat, ports.llm, ports.memory, ports.tools, shared.tool_settings, units.LlmUnit.service
# 联动：被 units.ChatUnit.service 导入
# 层级：L2 — 业务单元
"""Chat 在线工具目录、选择与循环协调器。"""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
import logging
import time

from core.tool_calling.runner import run_tool_loop
from ports.chat import ChatRequest
from ports.llm import LlmMessage, LlmResponse, LlmToolSpec
from ports.memory import MemoryScope
from ports.tools import ToolManager
from shared.tool_settings import ToolSettings
from units.LlmUnit.service import LlmService

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class ToolLoopOutcome:
    """一次普通模型调用或完整工具循环的统一结果。"""

    response: LlmResponse | None
    latency_ms: int
    error_type: str | None
    approval_ids: tuple[str, ...] = ()


class ToolLoopCoordinator:
    """负责工具可见性、工具目录和带总超时的 LLM 工具循环。"""

    def __init__(
        self,
        *,
        tool_manager: ToolManager | None,
        tool_settings: ToolSettings,
        llm_unit: LlmService,
    ) -> None:
        self._tool_manager = tool_manager
        self._tool_settings = tool_settings
        self._llm_unit = llm_unit

    def catalog(self, scope: MemoryScope, request: ChatRequest) -> str:
        """返回两级工具模式的一级目录；失败时退化为空目录。"""

        if (
            not self._tool_settings.enabled
            or self._tool_manager is None
            or not self._tool_settings.two_level_enabled
        ):
            return ""
        try:
            return self._tool_manager.tool_catalog(
                scope=scope,
                is_admin=request.is_admin,
                user_id=request.user_id,
            )
        except Exception as exc:  # noqa: BLE001 - catalog is optional context
            logger.warning("tool catalog build failed: %s", type(exc).__name__)
            return ""

    async def complete(
        self,
        *,
        messages: list[LlmMessage],
        scope: MemoryScope,
        request: ChatRequest,
        request_id: str,
        query_text: str,
    ) -> ToolLoopOutcome:
        """按可见工具决定普通完成或运行工具循环。"""

        tool_specs = self._available_specs(scope, request, query_text)
        if not tool_specs:
            response, latency_ms, error_type = await self._llm_unit.complete_chat(
                messages
            )
            return ToolLoopOutcome(response, latency_ms, error_type)

        loop_started = time.perf_counter()
        try:
            response, latency_ms, error_type, approval_ids = await asyncio.wait_for(
                self._run_loop(
                    messages=messages,
                    tool_specs=tool_specs,
                    scope=scope,
                    request=request,
                    request_id=request_id,
                ),
                timeout=self._tool_settings.total_timeout_seconds,
            )
            return ToolLoopOutcome(
                response,
                latency_ms,
                error_type,
                tuple(approval_ids),
            )
        except TimeoutError:
            return ToolLoopOutcome(
                None,
                int((time.perf_counter() - loop_started) * 1000),
                "ToolLoopTimeout",
            )
        except Exception as exc:  # noqa: BLE001 - online chat degrades safely
            logger.warning("tool loop failed: %s", type(exc).__name__)
            return ToolLoopOutcome(
                None,
                int((time.perf_counter() - loop_started) * 1000),
                type(exc).__name__,
            )

    def _available_specs(
        self,
        scope: MemoryScope,
        request: ChatRequest,
        query_text: str,
    ) -> list[LlmToolSpec]:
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

    async def _run_loop(
        self,
        *,
        messages: list[LlmMessage],
        tool_specs: list[LlmToolSpec],
        scope: MemoryScope,
        request: ChatRequest,
        request_id: str,
    ) -> tuple[LlmResponse | None, int, str | None, list[str]]:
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
