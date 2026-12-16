#!/usr/bin/env python3
# Inari · 调度端口：协议无关的对话任务调度
# 文件：system/ports/scheduler.py
# 版本：随 Inari 仓库统一管理
# 依赖：collections.abc, typing
# 联动：被 units.SchedulerUnit.service, verticals.ChatModule.service 导入
# 层级：L0 — Ports
"""调度端口：协议无关的对话任务调度。"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Protocol

ChatAction = Callable[[], Awaitable[None]]


# ============================================================================
# 1. 主要实现
# ============================================================================
class Scheduler(Protocol):
    """Scheduler：调度端口：协议无关的对话任务调度的端口/协议接口。"""
    def submit(
        self,
        action: ChatAction,
        *,
        scope: str,
        user_id: str,
        is_group: bool,
    ) -> None: ...

    async def close(self) -> None: ...
