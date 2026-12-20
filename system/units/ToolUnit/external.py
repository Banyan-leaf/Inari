#!/usr/bin/env python3
# Inari · 外部 MCP server 工具适配器
# 文件：system/units/ToolUnit/external.py
# 版本：随 Inari 仓库统一管理
# 依赖：hashlib, ports.mcp, ports.tools, re, shared.mcp_settings, shared.observability, time, typing, units.ToolUnit.metadata
# 联动：被 tests.integration.test_mcp_transport, units.McpUnit.service 导入
# 层级：L2 — 业务单元
"""外部 MCP server 工具适配器。"""

from __future__ import annotations

import hashlib
import re
from typing import Any

from ports.mcp import McpClient, McpRemoteTool
from ports.tools import ToolContext, ToolManifest, ToolResult
from shared.mcp_settings import McpServerConfig
from shared.observability import emit_event
from units.ToolUnit.metadata import (
    apply_tool_override,
    load_tool_overrides,
    resolve_tool_override,
)


# ============================================================================
# 1. 主要实现
# ============================================================================
def _local_name(server_name: str, remote_name: str) -> str:
    """_local_name：外部 MCP server 工具适配器的内部辅助操作。

    Args:
        server_name: 参数。（str）
        remote_name: 参数。（str）

    Returns:
        str。
    """
    base = re.sub(r"[^a-z0-9_]", "_", f"mcp_{server_name}_{remote_name}".lower())
    base = re.sub(r"_+", "_", base).strip("_")
    if not base or not base[0].isalpha():
        base = f"mcp_{base}"
    if len(base) > 64:
        digest = hashlib.sha1(f"{server_name}:{remote_name}".encode("utf-8")).hexdigest()[:8]
        base = f"{base[:55].rstrip('_')}_{digest}"
    return base


class ExternalMcpTool:
    """ExternalMcpTool：外部 MCP server 工具适配器。"""
    source = "mcp"

    def __init__(
        self,
        *,
        client: McpClient,
        server: McpServerConfig,
        remote: McpRemoteTool,
        metadata_overrides: dict[str, dict[str, object]] | None = None,
    ) -> None:
        """初始化实例。"""
        self._client = client
        self.server_name = server.name
        self._remote_name = remote.name
        annotations = remote.annotations or {}
        destructive = annotations.get("destructiveHint") is True
        read_only = annotations.get("readOnlyHint") is True
        if destructive:
            risk = "dangerous"
            requires_approval = True
        elif read_only:
            risk = "read"
            requires_approval = False
        else:
            risk = "write"
            requires_approval = True
        schema: dict[str, Any] = dict(remote.input_schema)
        if not schema:
            schema = {
                "type": "object",
                "properties": {},
                "additionalProperties": False,
            }
        tool_name = _local_name(server.name, remote.name)
        description = f"[MCP:{server.name}] {remote.description or remote.name}"
        category = {
            "secedgar": "finance",
            "context7": "documentation",
            "composio": "integration",
        }.get(server.name.lower(), "general")
        manifest = ToolManifest(
            name=tool_name,
            description=description[:1000],
            parameters=schema,
            risk=risk,  # type: ignore[arg-type]
            admin_only=server.admin_only,
            allowed_scopes=server.allowed_scopes,
            requires_approval=requires_approval,
            timeout_seconds=server.timeout_seconds,
            category=category,
            tags=tuple(dict.fromkeys((server.name, "mcp", risk, category))),
        )
        overrides = metadata_overrides
        if overrides is None:
            overrides = load_tool_overrides()
        override = resolve_tool_override(tool_name, overrides)
        if override:
            merged = dict(override)
            if isinstance(override.get("tags"), list):
                merged["tags"] = list(
                    dict.fromkeys(
                        (*manifest.tags, *(str(tag) for tag in override["tags"]))
                    )
                )
            manifest = apply_tool_override(manifest, merged)
        self.manifest = manifest

    async def execute(
        self, arguments: dict[str, Any], context: ToolContext
    ) -> ToolResult:
        """execute：实现外部 MCP server 工具适配器对应逻辑。

        Args:
            arguments: 参数对象。（dict[str, Any]）
            context: 调用上下文。（ToolContext）

        Returns:
            ToolResult。
        """
        import time

        started = time.perf_counter()
        try:
            ok, content = await self._client.call_tool(self._remote_name, arguments)
        except Exception as exc:
            emit_event(
                "mcp.call",
                request_id=context.request_id,
                server=self.server_name,
                tool=self._remote_name,
                ok=False,
                error_type=type(exc).__name__,
                latency_ms=int((time.perf_counter() - started) * 1000),
            )
            raise
        emit_event(
            "mcp.call",
            request_id=context.request_id,
            server=self.server_name,
            tool=self._remote_name,
            ok=ok,
            latency_ms=int((time.perf_counter() - started) * 1000),
        )
        return ToolResult(
            ok,
            content,
            None if ok else "McpToolError",
        )
