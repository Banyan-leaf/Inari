#!/usr/bin/env python3
# Inari · 对话场景垂直模块：把 ChatRequest 交给调度器并回送回复
# 文件：system/verticals/ChatModule/service.py
# 版本：随 Inari 仓库统一管理
# 依赖：ports.chat, ports.scheduler, typing
# 联动：被 composition.bootstrap, tests.unit.test_chat_module, verticals.ChatModule 导入
# 层级：L3 — 应用场景
"""对话场景垂直模块：把 ChatRequest 交给调度器并回送回复。"""

from __future__ import annotations

from ports.chat import ChatRequest, ChatResponder
from ports.scheduler import Scheduler


# ============================================================================
# 1. 主要实现
# ============================================================================
class ChatModule:
    """ChatModule：对话场景垂直模块：把 ChatRequest 交给调度器并回送回复。"""
    def __init__(self, *, responder: ChatResponder, scheduler: Scheduler) -> None:
        """初始化实例。"""
        self._responder = responder
        self._scheduler = scheduler

    async def respond(
        self,
        request: ChatRequest,
        *,
        is_group: bool,
    ) -> str | None:
        """经调度器执行一次对话；被 debounce/cooldown 丢弃时返回 None。

        Args:
            request: 标准化请求对象。（ChatRequest）
            is_group: 参数。（bool）

        Returns:
            回复文本；未执行时返回 None。
        """
        return await self._scheduler.run(
            lambda: self._responder.respond(request),
            scope=request.scope,
            user_id=request.user_id,
            is_group=is_group,
        )
