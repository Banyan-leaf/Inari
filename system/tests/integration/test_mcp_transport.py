#!/usr/bin/env python3
# Inari · test_mcp_transport
# 文件：system/tests/integration/test_mcp_transport.py
# 版本：随 Inari 仓库统一管理
# 依赖：adapters.driven.mcp.client, httpx, json, pathlib, ports.memory, shared.mcp_settings, shared.tool_settings, sys, units.ToolUnit.external, units.ToolUnit.manager, unittest
# 联动：无直接导入方
# 层级：Test — 单元/集成测试

"""测试模块：system/tests/integration/test_mcp_transport.py。"""
from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path

import httpx

from adapters.driven.mcp.client import HttpMcpClient, StdioMcpClient
from ports.memory import MemoryScope
from shared.mcp_settings import McpServerConfig
from shared.tool_settings import ToolSettings
from units.ToolUnit.external import ExternalMcpTool
from units.ToolUnit.manager import McpManager


# ============================================================================
# 1. 主要实现
# ============================================================================
class McpTransportTest(unittest.IsolatedAsyncioTestCase):
    """McpTransportTest：测试用例集合。"""
    async def test_stdio_discover_call_and_risk_mapping(self) -> None:
        """测试用例：test_stdio_discover_call_and_risk_mapping。"""
        server = Path(__file__).with_name("mock_mcp_server.py")
        config = McpServerConfig(
            name="mock",
            transport="stdio",
            command=(sys.executable, "-u", str(server)),
            timeout_seconds=10,
        )
        client = StdioMcpClient(config)
        try:
            await client.initialize()
            tools = await client.list_tools()
            self.assertEqual({tool.name for tool in tools}, {"mock_echo", "mock_write"})
            ok, text = await client.call_tool("mock_echo", {"text": "hi"})
            self.assertTrue(ok)
            self.assertEqual(text, "echo:hi")
            bad_ok, bad_text = await client.call_tool("missing", {})
            self.assertFalse(bad_ok)
            self.assertIn("unknown tool", bad_text)

            manager = McpManager(store=None, settings=ToolSettings())
            for remote in tools:
                manager.register(
                    ExternalMcpTool(client=client, server=config, remote=remote)
                )
            specs = manager.list_tool_specs(
                scope=MemoryScope("group", "1"), is_admin=True
            )
            self.assertEqual(len(specs), 2)
            workflows = {
                spec.name: manager.get_tool(spec.name).manifest
                for spec in specs
                if manager.get_tool(spec.name) is not None
            }
            read_tool = next(
                manifest
                for name, manifest in workflows.items()
                if name.endswith("mock_echo")
            )
            write_tool = next(
                manifest
                for name, manifest in workflows.items()
                if name.endswith("mock_write")
            )
            self.assertEqual(read_tool.risk, "read")
            self.assertFalse(read_tool.requires_approval)
            self.assertEqual(write_tool.risk, "dangerous")
            self.assertTrue(write_tool.requires_approval)
        finally:
            await client.close()

    async def test_http_json_and_sse_with_session_header(self) -> None:
        """测试用例：test_http_json_and_sse_with_session_header。"""
        seen = {"headers": [], "methods": []}

        def handler(request: httpx.Request) -> httpx.Response:
            payload = json.loads(request.content)
            method = payload.get("method")
            seen["methods"].append(method)
            seen["headers"].append(
                {
                    "authorization": request.headers.get("authorization"),
                    "mcp-session-id": request.headers.get("mcp-session-id"),
                }
            )
            if method == "notifications/initialized":
                return httpx.Response(202)
            if method == "initialize":
                return httpx.Response(
                    200,
                    headers={"mcp-session-id": "session-1"},
                    json={
                        "jsonrpc": "2.0",
                        "id": payload["id"],
                        "result": {
                            "protocolVersion": "2024-11-05",
                            "capabilities": {"tools": {}},
                            "serverInfo": {"name": "http-mock", "version": "0.1"},
                        },
                    },
                )
            if method == "tools/list":
                return httpx.Response(
                    200,
                    json={
                        "jsonrpc": "2.0",
                        "id": payload["id"],
                        "result": {
                            "tools": [
                                {
                                    "name": "http_echo",
                                    "description": "echo",
                                    "inputSchema": {
                                        "type": "object",
                                        "properties": {"text": {"type": "string"}},
                                        "required": ["text"],
                                        "additionalProperties": False,
                                    },
                                    "annotations": {"readOnlyHint": True},
                                }
                            ]
                        },
                    },
                )
            if method == "tools/call":
                body = (
                    "event: message\n"
                    "data: "
                    + json.dumps(
                        {
                            "jsonrpc": "2.0",
                            "id": payload["id"],
                            "result": {
                                "content": [{"type": "text", "text": "sse-ok"}],
                                "isError": False,
                            },
                        },
                        ensure_ascii=False,
                    )
                    + "\n\n"
                )
                return httpx.Response(
                    200,
                    headers={"content-type": "text/event-stream"},
                    text=body,
                )
            return httpx.Response(400)

        config = McpServerConfig(
            name="httpmock",
            transport="http",
            url="https://mcp.example.test",
            headers={"Authorization": "Bearer test"},
            timeout_seconds=5,
        )
        client = HttpMcpClient(config, transport=httpx.MockTransport(handler))
        try:
            await client.initialize()
            tools = await client.list_tools()
            self.assertEqual([tool.name for tool in tools], ["http_echo"])
            ok, text = await client.call_tool("http_echo", {"text": "hi"})
            self.assertTrue(ok)
            self.assertEqual(text, "sse-ok")
        finally:
            await client.close()
        self.assertEqual(
            seen["methods"],
            ["initialize", "notifications/initialized", "tools/list", "tools/call"],
        )
        self.assertTrue(all(entry["authorization"] == "Bearer test" for entry in seen["headers"]))
        self.assertEqual(seen["headers"][0]["mcp-session-id"], None)
        self.assertTrue(
            all(entry["mcp-session-id"] == "session-1" for entry in seen["headers"][1:])
        )


if __name__ == "__main__":
    unittest.main()
