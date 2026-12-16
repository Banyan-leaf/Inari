"""MCP 传输层端口：远程工具描述与客户端抽象。"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass(frozen=True, slots=True)
class McpRemoteTool:
    name: str
    description: str
    input_schema: dict[str, Any]
    annotations: dict[str, Any] = field(default_factory=dict)


class McpClient(Protocol):
    async def initialize(self) -> None: ...

    async def list_tools(self) -> list[McpRemoteTool]: ...

    async def call_tool(
        self, name: str, arguments: dict[str, Any]
    ) -> tuple[bool, str]: ...

    async def close(self) -> None: ...


class McpError(RuntimeError):
    """MCP 通信/协议错误，不包含密钥。"""
