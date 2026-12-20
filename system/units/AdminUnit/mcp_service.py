#!/usr/bin/env python3
"""管理台 MCP 生命周期用例。"""

from __future__ import annotations

from ports.admin_repository import JsonObject
from ports.mcp import McpAdminPort


class McpAdminService:
    """MCP server 查询、保存、开关、删除与刷新。"""

    def __init__(self, mcp_unit: McpAdminPort | None) -> None:
        self._mcp_unit = mcp_unit

    def _unit(self) -> McpAdminPort:
        if self._mcp_unit is None:
            raise RuntimeError("MCP service unavailable")
        return self._mcp_unit

    async def servers(self) -> list[JsonObject]:
        if self._mcp_unit is None:
            return []
        return await self._mcp_unit.servers()

    async def save(
        self, payload: JsonObject, actor: str = "web-admin"
    ) -> JsonObject:
        return await self._unit().save_server(payload, actor)

    async def delete(self, name: str, actor: str = "web-admin") -> JsonObject:
        return await self._unit().delete_server(name, actor)

    async def toggle(
        self, name: str, enabled: bool, actor: str = "web-admin"
    ) -> JsonObject:
        return await self._unit().toggle_server(name, enabled, actor)

    async def refresh(self, actor: str = "web-admin") -> JsonObject:
        return await self._unit().refresh(actor)
