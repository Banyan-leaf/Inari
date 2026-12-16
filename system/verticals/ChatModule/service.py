"""对话场景垂直模块：把 ChatRequest 交给调度器并回送回复。"""

from __future__ import annotations

from typing import Awaitable, Callable

from ports.chat import ChatRequest, ChatResponder
from ports.scheduler import Scheduler


class ChatModule:
    def __init__(self, *, responder: ChatResponder, scheduler: Scheduler) -> None:
        self._responder = responder
        self._scheduler = scheduler

    def submit(
        self,
        request: ChatRequest,
        deliver: Callable[[str], Awaitable[None]],
        *,
        is_group: bool,
    ) -> None:
        async def run() -> None:
            reply = await self._responder.respond(request)
            await deliver(reply)

        self._scheduler.submit(
            run,
            scope=request.scope,
            user_id=request.user_id,
            is_group=is_group,
        )
