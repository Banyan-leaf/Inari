#!/usr/bin/env python3
# Inari · MCP 传输层端口：远程工具描述与客户端抽象
# 文件：system/ports/mcp.py
# 版本：随 Inari 仓库统一管理
# 依赖：dataclasses, typing
# 联动：被 adapters.driven.mcp.client, units.McpUnit.service, units.ToolUnit.external 导入
# 层级：L0 — Ports
"""MCP 传输层端口：远程工具描述与客户端抽象。"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol


# ============================================================================
# 1. 主要实现
# ============================================================================
@dataclass(frozen=True, slots=True)
class McpRemoteTool:
    """McpRemoteTool：MCP 传输层端口：远程工具描述与客户端抽象。"""
    name: str
    description: str
    input_schema: dict[str, Any]
    annotations: dict[str, Any] = field(default_factory=dict[str, Any])


class McpClient(Protocol):
    """McpClient：MCP 传输层端口：远程工具描述与客户端抽象的端口/协议接口。"""
    async def initialize(self) -> None: ...

    async def list_tools(self) -> list[McpRemoteTool]: ...

    async def call_tool(
        self, name: str, arguments: dict[str, Any]
    ) -> tuple[bool, str]: ...

    async def close(self) -> None: ...


class McpAdminPort(Protocol):
    """管理台编排 MCP 生命周期时使用的入站端口。"""

    async def reload(self) -> None: ...

    async def servers(self) -> list[dict[str, Any]]: ...

    async def save_server(
        self, payload: dict[str, Any], actor: str
    ) -> dict[str, Any]: ...

    async def delete_server(self, name: str, actor: str) -> dict[str, Any]: ...

    async def toggle_server(
        self, name: str, enabled: bool, actor: str
    ) -> dict[str, Any]: ...

    async def refresh(self, actor: str) -> dict[str, Any]: ...

    def stable_config(
        self, servers: list[dict[str, Any]] | None = None
    ) -> list[dict[str, Any]]: ...

    async def snapshot_db_servers(self) -> list[dict[str, Any]]: ...


class McpError(RuntimeError):
    """MCP 通信/协议错误，不包含密钥。"""
