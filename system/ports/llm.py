"""LLM 端口：ChatUnit/MemoryUnit 只依赖这里的抽象。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Literal, Protocol, Sequence

ModelRole = Literal["chat", "utility"]


@dataclass(frozen=True, slots=True)
class LlmToolCall:
    id: str
    name: str
    arguments: str


@dataclass(frozen=True, slots=True)
class LlmToolSpec:
    name: str
    description: str
    parameters: dict[str, Any]


@dataclass(frozen=True, slots=True)
class LlmMessage:
    role: str
    content: str
    tool_calls: tuple[LlmToolCall, ...] = ()
    tool_call_id: str | None = None


@dataclass(frozen=True, slots=True)
class LlmResponse:
    text: str
    model: str
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    finish_reason: str | None = None
    reasoning_content: str | None = None
    reasoning_tokens: int = 0
    tool_calls: tuple[LlmToolCall, ...] = ()


class LlmError(RuntimeError):
    """在线模型调用失败；消息中不包含密钥或完整请求体。"""


class LlmClient(Protocol):
    async def chat(
        self,
        messages: Sequence[LlmMessage],
        *,
        model_role: ModelRole = "chat",
        temperature: float = 0.7,
        json_mode: bool = False,
        tools: Sequence[LlmToolSpec] | None = None,
        tool_choice: str | None = None,
    ) -> LlmResponse: ...

    async def aclose(self) -> None: ...
