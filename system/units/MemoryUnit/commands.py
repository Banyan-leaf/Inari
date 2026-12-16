"""用户可读的记忆管理命令实现。"""

from __future__ import annotations

from ports.memory import MemoryScope, MemoryStore
from ports.memory_admin import MemoryCommandRequest


class MemoryCommandService:
    def __init__(self, store: MemoryStore) -> None:
        self._store = store

    @staticmethod
    def _target(request: MemoryCommandRequest) -> tuple[MemoryScope, str | None]:
        scope = MemoryScope.parse(request.scope)
        subject = request.user_id if scope.type == "group" else None
        return scope, subject

    async def show_memories(self, request: MemoryCommandRequest) -> str:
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
        scope, subject = self._target(request)
        count = await self._store.forget_memories(scope, subject_user_id=subject)
        if count:
            return f"已忘掉 {count} 条关于你的长期记忆。"
        return "没有找到关于你的长期记忆。"

    async def forget_scope(self, request: MemoryCommandRequest) -> str:
        scope = MemoryScope.parse(request.scope)
        count = await self._store.forget_memories(scope, subject_user_id=None)
        if count:
            return f"已清理当前会话的 {count} 条长期记忆。"
        return "当前会话没有可清理的长期记忆。"
