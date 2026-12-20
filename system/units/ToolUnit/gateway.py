#!/usr/bin/env python3
# Inari · 两层工具网关：先选大工具，再异步展开小工具，最后按名调用小工具
# 文件：system/units/ToolUnit/gateway.py
# 版本：随 Inari 仓库统一管理
# 依赖：ports.tools, typing
# 联动：被 composition.runtime 注册；被 units.ToolUnit.manager 调用
# 层级：L2 — 业务单元
"""两层工具网关工具（inari_select_tools / inari_call_tool）。"""

from __future__ import annotations

from dataclasses import replace
from typing import Any, cast

from ports.tools import (
    ToolContext,
    ToolExample,
    ToolGatewayPort,
    ToolManifest,
    ToolResult,
)


class SelectToolsTool:
    """一级大工具目录确定后，异步展开其下的小工具清单。"""

    is_gateway = True
    source = "builtin"

    manifest = ToolManifest(
        name="inari_select_tools",
        description=(
            "根据系统提示 <tool_catalog> 中的大工具 ID，异步展开所选大工具的小工具清单"
            "（含名称、说明、参数 schema）。先调用本工具，再用 inari_call_tool 调用具体小工具。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "groups": {
                    "type": "array",
                    "items": {"type": "string"},
                    "minItems": 1,
                    "maxItems": 8,
                    "description": "大工具 ID 列表，例如 mcp:valyu、mcp:brightdata、composio:tavily。",
                },
                "query": {
                    "type": "string",
                    "description": "当前用户需求或关键词，用来筛选/排序小工具。",
                },
                "limit": {
                    "type": "integer",
                    "minimum": 1,
                    "maximum": 20,
                    "description": "每个大工具最多返回多少个小工具，默认 12。",
                },
            },
            "required": ["groups"],
            "additionalProperties": False,
        },
        risk="read",
        category="general",
        tags=("工具目录", "工具选择", "MCP", "Composio", "tool search"),
        when_to_use="模型已从 <tool_catalog> 选定相关大工具，需要查看/选择其下具体小工具时使用。",
        when_not_to_use="用户只是闲聊、不需要外部工具，或已明确知道要调用的已展开小工具时不要重复调用。",
        returns="所选大工具的小工具清单，包含调用名 tool、说明和参数 schema。",
        examples=(ToolExample("查看 Valyu 搜索有哪些小工具", {"groups": ["mcp:valyu"], "query": "网页搜索"}),),
    )
    timeout_seconds = 55.0

    def __init__(self, manager: ToolGatewayPort) -> None:
        self._manager = manager
        # 网关本身要留足内部异步搜索/取 schema 的时间
        self.manifest = replace(
            self.__class__.manifest, timeout_seconds=self.timeout_seconds
        )

    async def execute(
        self, arguments: dict[str, Any], context: ToolContext
    ) -> ToolResult:
        content = await self._manager.select_small_tools(
            groups=arguments.get("groups"),
            query=str(arguments.get("query") or ""),
            context=context,
            limit=int(arguments.get("limit") or 12),
        )
        return ToolResult(True, content)


class CallToolTool:
    """调用已展开的小工具；Composio 小工具经 MULTI_EXECUTE 统一执行。"""

    is_gateway = True
    source = "builtin"

    manifest = ToolManifest(
        name="inari_call_tool",
        description=(
            "调用 inari_select_tools 返回的小工具。tool 字段填小工具清单里的 tool 值"
            "（原生 MCP 工具名，或 composio:<TOOL_SLUG>）；arguments 按该小工具的 "
            "parameters schema 填写对象。权限、审批、超时和审计仍由 Inari 工具管理器执行。"
        ),
        parameters={
            "type": "object",
            "properties": {
                "tool": {
                    "type": "string",
                    "minLength": 1,
                    "description": "小工具调用名：mcp 工具名，或 composio:<TOOL_SLUG>。",
                },
                "arguments": {
                    "type": "object",
                    "description": "小工具参数对象，必须符合 inari_select_tools 返回的 parameters schema。",
                },
            },
            "required": ["tool", "arguments"],
            "additionalProperties": False,
        },
        risk="read",
        category="general",
        tags=("执行工具", "调用工具", "MCP", "Composio"),
        when_to_use="已通过 inari_select_tools 获得小工具及其参数 schema，准备执行具体动作时使用。",
        when_not_to_use="尚未展开小工具、参数不确定，或只是查询工具目录时不要使用。",
        returns="具体小工具的执行结果；写操作/危险操作可能返回管理员审批编号。",
        examples=(ToolExample("用 Valyu 搜索最新消息", {"tool": "mcp_valyu_valyu_search", "arguments": {"query": "..."}}),),
    )
    timeout_seconds = 50.0

    def __init__(self, manager: ToolGatewayPort) -> None:
        self._manager = manager
        self.manifest = replace(
            self.__class__.manifest, timeout_seconds=self.timeout_seconds
        )

    async def execute(
        self, arguments: dict[str, Any], context: ToolContext
    ) -> ToolResult:
        tool_name = str(arguments.get("tool") or "").strip()
        tool_arguments = arguments.get("arguments")
        normalized_arguments = (
            cast(dict[str, Any], tool_arguments)
            if isinstance(tool_arguments, dict)
            else {}
        )
        return await self._manager.call_small_tool(
            tool_name=tool_name,
            arguments=normalized_arguments,
            context=context,
        )
