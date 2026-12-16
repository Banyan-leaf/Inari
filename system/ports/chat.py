"""对话端口：领域层只依赖这里的抽象，不依赖 OneBot/NoneBot。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True, slots=True)
class ChatRequest:
    """一次进入对话核心的标准化请求。"""

    scope: str
    user_id: str
    text: str
    source_msg_id: int | None = None
    is_admin: bool = False


class ChatResponder(Protocol):
    """Chat Core 的最小应答接口。"""

    async def respond(self, request: ChatRequest) -> str:
        """返回要发送给用户的纯文本回复。"""
        ...
