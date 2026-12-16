"""外部 MCP server 工具适配器。"""

from __future__ import annotations

import hashlib
import re
from typing import Any

from ports.mcp import McpClient, McpRemoteTool
from ports.tools import ToolContext, ToolManifest, ToolResult
from shared.mcp_settings import McpServerConfig
from shared.observability import emit_event


def _local_name(server_name: str, remote_name: str) -> str:
    base = re.sub(r"[^a-z0-9_]", "_", f"mcp_{server_name}_{remote_name}".lower())
    base = re.sub(r"_+", "_", base).strip("_")
    if not base or not base[0].isalpha():
        base = f"mcp_{base}"
    if len(base) > 64:
        digest = hashlib.sha1(f"{server_name}:{remote_name}".encode("utf-8")).hexdigest()[:8]
        base = f"{base[:55].rstrip('_')}_{digest}"
    return base


class ExternalMcpTool:
    source = "mcp"

    def __init__(
        self,
        *,
        client: McpClient,
        server: McpServerConfig,
        remote: McpRemoteTool,
    ) -> None:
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
        schema = remote.input_schema
        if not isinstance(schema, dict):
            schema = {"type": "object", "properties": {}, "additionalProperties": False}
        description = f"[MCP:{server.name}] {remote.description or remote.name}"
        self.manifest = ToolManifest(
            name=_local_name(server.name, remote.name),
            description=description[:1000],
            parameters=schema,
            risk=risk,  # type: ignore[arg-type]
            admin_only=server.admin_only,
            allowed_scopes=server.allowed_scopes,
            requires_approval=requires_approval,
            timeout_seconds=server.timeout_seconds,
        )

    async def execute(
        self, arguments: dict[str, Any], context: ToolContext
    ) -> ToolResult:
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
