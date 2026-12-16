"""记忆命令端口：OneBot 驱动层不直接依赖仓储实现。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True, slots=True)
class MemoryCommandRequest:
    scope: str
    user_id: str


class MemoryAdmin(Protocol):
    async def show_memories(self, request: MemoryCommandRequest) -> str: ...

    async def forget_me(self, request: MemoryCommandRequest) -> str: ...

    async def forget_scope(self, request: MemoryCommandRequest) -> str: ...
