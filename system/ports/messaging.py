"""消息发送端口。"""

from __future__ import annotations

from typing import Protocol


class Messaging(Protocol):
    async def send_to_scope(self, scope: str, text: str) -> bool: ...
