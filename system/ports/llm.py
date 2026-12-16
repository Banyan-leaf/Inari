#!/usr/bin/env python3
# Inari · LLM 端口：ChatUnit/MemoryUnit 只依赖这里的抽象
# 文件：system/ports/llm.py
# 版本：随 Inari 仓库统一管理
# 依赖：dataclasses, typing
# 联动：被 adapters.driven.ai.deepseek, core.dialog.builder, core.tool_calling.runner, ports.db.tools, scripts.eval_memory, tests.integration.test_chat_flow, tests.unit.test_graph 等 导入
# 层级：L0 — Ports
"""LLM 端口：ChatUnit/MemoryUnit 只依赖这里的抽象。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal, Protocol, Sequence

ModelRole = Literal["chat", "utility"]


# ============================================================================
# 1. 主要实现
# ============================================================================
@dataclass(frozen=True, slots=True)
class LlmToolCall:
    """LlmToolCall：LLM 端口：ChatUnit/MemoryUnit 只依赖这里的抽象。"""
    id: str
    name: str
    arguments: str


@dataclass(frozen=True, slots=True)
class LlmToolSpec:
    """LlmToolSpec：LLM 端口：ChatUnit/MemoryUnit 只依赖这里的抽象。"""
    name: str
    description: str
    parameters: dict[str, Any]


@dataclass(frozen=True, slots=True)
class LlmMessage:
    """LlmMessage：LLM 端口：ChatUnit/MemoryUnit 只依赖这里的抽象。"""
    role: str
    content: str
    tool_calls: tuple[LlmToolCall, ...] = ()
    tool_call_id: str | None = None


@dataclass(frozen=True, slots=True)
class LlmResponse:
    """LlmResponse：LLM 端口：ChatUnit/MemoryUnit 只依赖这里的抽象。"""
    text: str
    model: str
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    finish_reason: str | None = None
    reasoning_content: str | None = None
    reasoning_tokens: int = 0
    tool_calls: tuple[LlmToolCall, ...] = ()


class LlmError(RuntimeError):
    """在线模型调用失败；消息中不包含密钥或完整请求体。"""


class LlmClient(Protocol):
    """LlmClient：LLM 端口：ChatUnit/MemoryUnit 只依赖这里的抽象的端口/协议接口。"""
    async def chat(
        self,
        messages: Sequence[LlmMessage],
        *,
        model_role: ModelRole = "chat",
        temperature: float = 0.7,
        json_mode: bool = False,
        tools: Sequence[LlmToolSpec] | None = None,
        tool_choice: str | None = None,
    ) -> LlmResponse: ...

    async def aclose(self) -> None: ...
