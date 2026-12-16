"""调度端口：协议无关的对话任务调度。"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Protocol

ChatAction = Callable[[], Awaitable[None]]


class Scheduler(Protocol):
    def submit(
        self,
        action: ChatAction,
        *,
        scope: str,
        user_id: str,
        is_group: bool,
    ) -> None: ...

    async def close(self) -> None: ...
