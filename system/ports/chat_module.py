"""对话场景端口：入站适配器通过它提交群聊/私聊场景任务。"""

from __future__ import annotations

from typing import Awaitable, Callable, Protocol

from ports.chat import ChatRequest


class ChatScenario(Protocol):
    def submit(
        self,
        request: ChatRequest,
        deliver: Callable[[str], Awaitable[None]],
        *,
        is_group: bool,
    ) -> None: ...
