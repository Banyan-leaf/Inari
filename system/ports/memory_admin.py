#!/usr/bin/env python3
# Inari · 记忆命令端口：OneBot 驱动层不直接依赖仓储实现
# 文件：system/ports/memory_admin.py
# 版本：随 Inari 仓库统一管理
# 依赖：dataclasses, typing
# 联动：被 adapters.driving.onebot.handlers, composition.runtime, tests.integration.test_memory_admin, units.MemoryUnit.commands 导入
# 层级：L0 — Ports
"""记忆命令端口：OneBot 驱动层不直接依赖仓储实现。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


# ============================================================================
# 1. 主要实现
# ============================================================================
@dataclass(frozen=True, slots=True)
class MemoryCommandRequest:
    """MemoryCommandRequest：记忆命令端口：OneBot 驱动层不直接依赖仓储实现。"""
    scope: str
    user_id: str


class MemoryAdmin(Protocol):
    """MemoryAdmin：记忆命令端口：OneBot 驱动层不直接依赖仓储实现的端口/协议接口。"""
    async def show_memories(self, request: MemoryCommandRequest) -> str: ...

    async def forget_me(self, request: MemoryCommandRequest) -> str: ...

    async def forget_scope(self, request: MemoryCommandRequest) -> str: ...

    async def remember(self, request: MemoryCommandRequest, text: str) -> str: ...

    async def forget_matching(self, request: MemoryCommandRequest, query: str) -> str: ...

    async def correct(
        self, request: MemoryCommandRequest, memory_ref: str, new_content: str
    ) -> str: ...
