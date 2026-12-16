#!/usr/bin/env python3
# Inari · 对话场景端口：入站适配器通过它提交群聊/私聊场景任务
# 文件：system/ports/chat_module.py
# 版本：随 Inari 仓库统一管理
# 依赖：ports.chat, typing
# 联动：被 adapters.driving.onebot.handlers 导入
# 层级：L0 — Ports
"""对话场景端口：入站适配器通过它提交群聊/私聊场景任务。"""

from __future__ import annotations

from typing import Awaitable, Callable, Protocol

from ports.chat import ChatRequest


# ============================================================================
# 1. 主要实现
# ============================================================================
class ChatScenario(Protocol):
    """ChatScenario：对话场景端口：入站适配器通过它提交群聊/私聊场景任务的端口/协议接口。"""
    def submit(
        self,
        request: ChatRequest,
        deliver: Callable[[str], Awaitable[None]],
        *,
        is_group: bool,
    ) -> None: ...
