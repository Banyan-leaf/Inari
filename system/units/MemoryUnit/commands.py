#!/usr/bin/env python3
# Inari · 用户可读的记忆管理命令实现
# 文件：system/units/MemoryUnit/commands.py
# 版本：随 Inari 仓库统一管理
# 依赖：ports.memory, ports.memory_admin
# 联动：被 composition.runtime, tests.integration.test_memory_admin 导入
# 层级：L2 — 业务单元
"""用户可读的记忆管理命令实现。"""

from __future__ import annotations

from ports.memory import MemoryScope, MemoryStore
from ports.memory_admin import MemoryCommandRequest


# ============================================================================
# 1. 主要实现
# ============================================================================
class MemoryCommandService:
    """MemoryCommandService：用户可读的记忆管理命令实现。"""
    def __init__(self, store: MemoryStore) -> None:
        """初始化实例。"""
        self._store = store

    @staticmethod
    def _target(request: MemoryCommandRequest) -> tuple[MemoryScope, str | None]:
        """_target：用户可读的记忆管理命令实现的内部辅助操作。

        Args:
            request: 标准化请求对象。（MemoryCommandRequest）

        Returns:
            tuple[MemoryScope, str | None]。
        """
        scope = MemoryScope.parse(request.scope)
        subject = request.user_id if scope.type == "group" else None
        return scope, subject

    async def show_memories(self, request: MemoryCommandRequest) -> str:
        """show_memories：实现用户可读的记忆管理命令实现对应逻辑。

        Args:
            request: 标准化请求对象。（MemoryCommandRequest）

        Returns:
            str。
        """
        scope, subject = self._target(request)
        memories = await self._store.list_memories(
            scope, limit=10, subject_user_id=subject
        )
        if not memories:
            return "当前没有关于你的长期记忆。"
        lines = [f"当前关于你的长期记忆（{len(memories)} 条）："]
        for index, memory in enumerate(memories, start=1):
            content = " ".join(memory.content.split())
            if len(content) > 80:
                content = content[:79].rstrip() + "…"
            lines.append(f"{index}. [{memory.kind}] {content}")
        return "\n".join(lines)

    async def forget_me(self, request: MemoryCommandRequest) -> str:
        """forget_me：实现用户可读的记忆管理命令实现对应逻辑。

        Args:
            request: 标准化请求对象。（MemoryCommandRequest）

        Returns:
            str。
        """
        scope, subject = self._target(request)
        count = await self._store.forget_memories(scope, subject_user_id=subject)
        if count:
            return f"已忘掉 {count} 条关于你的长期记忆。"
        return "没有找到关于你的长期记忆。"

    async def forget_scope(self, request: MemoryCommandRequest) -> str:
        """forget_scope：实现用户可读的记忆管理命令实现对应逻辑。

        Args:
            request: 标准化请求对象。（MemoryCommandRequest）

        Returns:
            str。
        """
        scope = MemoryScope.parse(request.scope)
        count = await self._store.forget_memories(scope, subject_user_id=None)
        if count:
            return f"已清理当前会话的 {count} 条长期记忆。"
        return "当前会话没有可清理的长期记忆。"
