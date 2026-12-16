"""LLM 对话消息构建；与具体聊天协议无关。"""

from __future__ import annotations

from typing import Sequence

from ports.llm import LlmMessage
from ports.memory import StoredMessage


class DialogBuilder:
    def __init__(self, system_prompt: str) -> None:
        self._system_prompt = system_prompt

    def build(
        self,
        memory_block: str,
        history: Sequence[StoredMessage],
        current_text: str,
        graph_block: str = "",
    ) -> list[LlmMessage]:
        system_content = f"{self._system_prompt}\n\n{memory_block}"
        if graph_block:
            system_content = f"{system_content}\n\n{graph_block}"
        messages = [LlmMessage(role="system", content=system_content)]
        for message in history:
            if message.role in ("user", "assistant"):
                messages.append(LlmMessage(role=message.role, content=message.content))
        messages.append(LlmMessage(role="user", content=current_text))
        return messages
