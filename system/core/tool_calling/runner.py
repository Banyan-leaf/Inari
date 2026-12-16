#!/usr/bin/env python3
# Inari · LLM 工具调用循环（轮次/调用上限、工具执行、结果回填）
# 文件：system/core/tool_calling/runner.py
# 版本：随 Inari 仓库统一管理
# 依赖：ports.chat, ports.llm, ports.memory, ports.tools, shared.tool_settings, time, typing
# 联动：被 units.ChatUnit.service 导入
# 层级：L1 — 协议无关内核
"""LLM 工具调用循环（轮次/调用上限、工具执行、结果回填）。"""

from __future__ import annotations

from typing import Awaitable, Callable
import time

from ports.chat import ChatRequest
from ports.llm import LlmMessage, LlmResponse, LlmToolSpec
from ports.memory import MemoryScope
from shared.tool_settings import ToolSettings
from ports.tools import ToolContext, ToolManager


# ============================================================================
# 1. 主要实现
# ============================================================================
async def run_tool_loop(
    *,
    messages: list[LlmMessage],
    tool_specs: list[LlmToolSpec],
    scope: MemoryScope,
    request: ChatRequest,
    request_id: str,
    tool_manager: ToolManager | None,
    tool_settings: ToolSettings,
    complete_with_retry: Callable[..., Awaitable[tuple[LlmResponse | None, int, str | None]]],
    log_usage: Callable[..., Awaitable[None]],
) -> tuple[LlmResponse | None, int, str | None, list[str]]:
    """run_tool_loop：实现LLM 工具调用循环（轮次/调用上限、工具执行、结果回填）对应逻辑。

    Args:
        messages: 消息列表。（list[LlmMessage]）
        tool_specs: 参数。（list[LlmToolSpec]）
        scope: 记忆作用域。（MemoryScope）
        request: 标准化请求对象。（ChatRequest）
        request_id: 参数。（str）
        tool_manager: 参数。（ToolManager | None）
        tool_settings: 参数。（ToolSettings）
        complete_with_retry: 参数。（Callable[..., Awaitable[tuple[LlmResponse | None, int, str | None]]]）
        log_usage: 参数。（Callable[..., Awaitable[None]]）

    Returns:
        tuple[LlmResponse | None, int, str | None, list[str]]。
    """
    started = time.perf_counter()
    manager = tool_manager
    if manager is None:
        return None, 0, "ToolManagerUnavailable", []
    max_rounds = tool_settings.max_tool_rounds
    total_calls = 0
    approval_ids: list[str] = []
    for round_index in range(max_rounds + 1):
        allow_tools = tool_specs if round_index < max_rounds else None
        response, call_latency, error_type = await complete_with_retry(
            messages, tools=allow_tools
        )
        if response is None:
            return (
                None,
                int((time.perf_counter() - started) * 1000),
                error_type,
                approval_ids,
            )
        if allow_tools is None:
            if response.text.strip():
                return (
                    response,
                    int((time.perf_counter() - started) * 1000),
                    None,
                    approval_ids,
                )
            return (
                None,
                int((time.perf_counter() - started) * 1000),
                "ToolRoundsExhausted",
                approval_ids,
            )
        if not response.tool_calls:
            return (
                response,
                int((time.perf_counter() - started) * 1000),
                None,
                approval_ids,
            )
        await log_usage(request_id, scope, "chat_tool", response, call_latency)
        messages.append(
            LlmMessage(
                role="assistant",
                content=response.text or "",
                tool_calls=response.tool_calls,
            )
        )
        context = ToolContext(
            scope=scope,
            user_id=request.user_id,
            request_id=request_id,
            is_admin=request.is_admin,
            request_text=request.text,
        )
        for index, call in enumerate(response.tool_calls):
            if (
                index >= tool_settings.max_calls_per_round
                or total_calls >= tool_settings.total_max_calls
            ):
                result = await manager.reject_tool_call(
                    call.name,
                    call.arguments,
                    context,
                    "工具调用次数达到本轮或总上限。",
                    "ToolLimitExceeded",
                )
            else:
                total_calls += 1
                result = await manager.execute_tool_call(
                    call.name, call.arguments, context
                )
                if result.approval_id is not None:
                    approval_ids.append(str(result.approval_id))
            messages.append(
                LlmMessage(
                    role="tool",
                    content=manager.format_tool_result(call.name, result),
                    tool_call_id=call.id,
                )
            )
    return (
        None,
        int((time.perf_counter() - started) * 1000),
        "ToolRoundsExhausted",
        approval_ids,
    )
