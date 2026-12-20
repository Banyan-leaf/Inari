#!/usr/bin/env python3
# Inari · MCP 客户端：stdio(newline JSON-RPC) 与 HTTP(JSON / SSE)
# 文件：system/adapters/driven/mcp/client.py
# 版本：随 Inari 仓库统一管理
# 依赖：asyncio, httpx, json, os, ports.mcp, shared.mcp_settings, typing
# 联动：被 composition.runtime, tests.integration.test_mcp_transport 导入
# 层级：Adapter — Driven / mcp
"""MCP 客户端：stdio(newline JSON-RPC) 与 HTTP(JSON / SSE)。"""

from __future__ import annotations

import asyncio
import json
import os
from typing import Any, cast

import httpx

from ports.mcp import McpError, McpRemoteTool
from shared.mcp_settings import McpServerConfig

JsonObject = dict[str, Any]


def _json_object(value: object) -> JsonObject:
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in cast(dict[object, Any], value).items()}


def _json_list(value: object) -> list[object]:
    return cast(list[object], value) if isinstance(value, list) else []

# MCP stdio 子进程只继承运行所需的非敏感环境；避免泄露 DB/AI/OneBot/Admin Token。
_MINIMAL_ENV_KEYS = (
    "PATH",
    "HOME",
    "LANG",
    "LC_ALL",
    "LC_CTYPE",
    "TZ",
    "PYTHONUNBUFFERED",
    "PYTHONIOENCODING",
    "PYTHONPATH",
    "VIRTUAL_ENV",
    "TMPDIR",
    "TEMP",
    "TMP",
)


# ============================================================================
# 1. 主要实现
# ============================================================================
def _parse_tools(result: object) -> list[McpRemoteTool]:
    """_parse_tools：MCP 客户端：stdio(newline JSON-RPC) 与 HTTP(JSON / SSE)的内部辅助操作。

    Args:
        result: 执行结果。（object）

    Returns:
        list[McpRemoteTool]。
    """
    if not isinstance(result, dict):
        return []
    result_object = _json_object(cast(object, result))
    raw_tools = _json_list(result_object.get("tools"))
    tools: list[McpRemoteTool] = []
    for raw_value in raw_tools:
        raw = _json_object(raw_value)
        name = str(raw.get("name") or "").strip()
        if not name:
            continue
        schema_value = raw.get("inputSchema")
        schema: JsonObject = _json_object(schema_value)
        if not schema:
            schema = {"type": "object", "properties": {}, "additionalProperties": False}
        annotations = _json_object(raw.get("annotations"))
        tools.append(
            McpRemoteTool(
                name=name,
                description=str(raw.get("description") or ""),
                input_schema=schema,
                annotations=annotations,
            )
        )
    return tools


def _parse_call_result(result: object) -> tuple[bool, str]:
    """_parse_call_result：MCP 客户端：stdio(newline JSON-RPC) 与 HTTP(JSON / SSE)的内部辅助操作。

    Args:
        result: 执行结果。（object）

    Returns:
        tuple[bool, str]。
    """
    if not isinstance(result, dict):
        return False, "MCP tool returned an invalid result"
    result_object = _json_object(cast(object, result))
    content = _json_list(result_object.get("content"))
    parts: list[str] = []
    if content:
        for item_value in content:
            item = _json_object(item_value)
            if item.get("type") == "text":
                parts.append(str(item.get("text") or ""))
            else:
                parts.append(json.dumps(item, ensure_ascii=False))
    text = "\n".join(part for part in parts if part).strip()
    is_error = bool(result_object.get("isError"))
    if not text:
        text = "MCP tool returned an error" if is_error else "(空结果)"
    return not is_error, text


class StdioMcpClient:
    """StdioMcpClient：MCP 客户端：stdio(newline JSON-RPC) 与 HTTP(JSON / SSE)。"""
    def __init__(self, config: McpServerConfig) -> None:
        """初始化实例。"""
        self._config = config
        self._process: asyncio.subprocess.Process | None = None
        self._stdout: asyncio.StreamReader | None = None
        self._stdin: asyncio.StreamWriter | None = None
        self._lock = asyncio.Lock()
        self._next_id = 0

    async def _ensure_process(self) -> None:
        """_ensure_process：MCP 客户端：stdio(newline JSON-RPC) 与 HTTP(JSON / SSE)的内部辅助操作。

        Returns:
            None。
        """
        if self._process is not None and self._process.returncode is None:
            return
        env = {key: os.environ[key] for key in _MINIMAL_ENV_KEYS if key in os.environ}
        env.update(self._config.env)
        self._process = await asyncio.create_subprocess_exec(
            *self._config.command,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            env=env,
            cwd=self._config.cwd or "/tmp",
        )
        self._stdout = self._process.stdout
        self._stdin = self._process.stdin
        if self._stdout is None or self._stdin is None:
            raise McpError("MCP stdio process pipes unavailable")

    async def _request(
        self, method: str, params: dict[str, Any], timeout: float | None = None
    ) -> dict[str, Any]:
        """_request：MCP 客户端：stdio(newline JSON-RPC) 与 HTTP(JSON / SSE)的内部辅助操作。

        Args:
            method: 参数。（str）
            params: 参数。（dict[str, Any]）
            timeout: 参数。（float | None）

        Returns:
            dict[str, Any]。
        """
        await self._ensure_process()
        assert self._stdout is not None and self._stdin is not None
        async with self._lock:
            self._next_id += 1
            request_id = self._next_id
            payload = {
                "jsonrpc": "2.0",
                "id": request_id,
                "method": method,
                "params": params,
            }
            self._stdin.write(
                (json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8")
            )
            await self._stdin.drain()
            loop = asyncio.get_running_loop()
            deadline = loop.time() + (timeout or self._config.timeout_seconds)
            while True:
                remaining = deadline - loop.time()
                if remaining <= 0:
                    raise McpError("MCP stdio request timed out")
                try:
                    line = await asyncio.wait_for(
                        self._stdout.readline(), timeout=remaining
                    )
                except asyncio.TimeoutError as exc:
                    raise McpError("MCP stdio request timed out") from exc
                if not line:
                    raise McpError("MCP stdio server closed")
                try:
                    message = _json_object(json.loads(line.decode("utf-8")))
                except (UnicodeDecodeError, ValueError):
                    continue
                if message.get("id") != request_id:
                    continue
                if "error" in message:
                    raise McpError("MCP stdio server returned error")
                return _json_object(message.get("result"))

    async def _notify(self, method: str, params: dict[str, Any] | None = None) -> None:
        """_notify：MCP 客户端：stdio(newline JSON-RPC) 与 HTTP(JSON / SSE)的内部辅助操作。

        Args:
            method: 参数。（str）
            params: 参数。（dict[str, Any] | None）

        Returns:
            None。
        """
        await self._ensure_process()
        assert self._stdin is not None
        async with self._lock:
            payload: dict[str, Any] = {"jsonrpc": "2.0", "method": method}
            if params is not None:
                payload["params"] = params
            self._stdin.write(
                (json.dumps(payload, ensure_ascii=False) + "\n").encode("utf-8")
            )
            await self._stdin.drain()

    async def initialize(self) -> None:
        """initialize：实现MCP 客户端：stdio(newline JSON-RPC) 与 HTTP(JSON / SSE)对应逻辑。

        Returns:
            None。
        """
        await self._request(
            "initialize",
            {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "Inari", "version": "0.1.0"},
            },
        )
        await self._notify("notifications/initialized")

    async def list_tools(self) -> list[McpRemoteTool]:
        """list_tools：实现MCP 客户端：stdio(newline JSON-RPC) 与 HTTP(JSON / SSE)对应逻辑。

        Returns:
            list[McpRemoteTool]。
        """
        result = await self._request("tools/list", {})
        return _parse_tools(result)

    async def call_tool(
        self, name: str, arguments: dict[str, Any]
    ) -> tuple[bool, str]:
        """call_tool：实现MCP 客户端：stdio(newline JSON-RPC) 与 HTTP(JSON / SSE)对应逻辑。

        Args:
            name: 名称。（str）
            arguments: 参数对象。（dict[str, Any]）

        Returns:
            tuple[bool, str]。
        """
        result = await self._request(
            "tools/call", {"name": name, "arguments": arguments}
        )
        return _parse_call_result(result)

    async def close(self) -> None:
        """close：实现MCP 客户端：stdio(newline JSON-RPC) 与 HTTP(JSON / SSE)对应逻辑。

        Returns:
            None。
        """
        if self._stdin is not None:
            try:
                self._stdin.close()
                await self._stdin.wait_closed()
            except Exception:  # noqa: BLE001
                pass
        if self._process is not None:
            if self._process.returncode is None:
                try:
                    self._process.terminate()
                    await asyncio.wait_for(self._process.wait(), timeout=2.0)
                except Exception:  # noqa: BLE001
                    if self._process.returncode is None:
                        self._process.kill()
                        await self._process.wait()
            self._process = None
            self._stdout = None
            self._stdin = None


class HttpMcpClient:
    """HttpMcpClient：MCP 客户端：stdio(newline JSON-RPC) 与 HTTP(JSON / SSE)。"""
    def __init__(
        self,
        config: McpServerConfig,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        """初始化实例。"""
        if not config.url:
            raise McpError("MCP http url is required")
        self._url = config.url
        self._client = httpx.AsyncClient(
            timeout=httpx.Timeout(config.timeout_seconds),
            headers=dict(config.headers),
            transport=transport,
        )
        self._lock = asyncio.Lock()
        self._next_id = 0
        self._session_id: str | None = None

    def _headers(self) -> dict[str, str]:
        """_headers：MCP 客户端：stdio(newline JSON-RPC) 与 HTTP(JSON / SSE)的内部辅助操作。

        Returns:
            dict[str, str]。
        """
        headers = {
            "Content-Type": "application/json",
            "Accept": "application/json, text/event-stream",
        }
        if self._session_id:
            headers["Mcp-Session-Id"] = self._session_id
        return headers

    async def _post(self, payload: dict[str, Any]) -> dict[str, Any] | None:
        """_post：MCP 客户端：stdio(newline JSON-RPC) 与 HTTP(JSON / SSE)的内部辅助操作。

        Args:
            payload: 参数。（dict[str, Any]）

        Returns:
            dict[str, Any] | None。
        """
        async with self._lock:
            response = await self._client.post(
                self._url, json=payload, headers=self._headers()
            )
            if response.headers.get("mcp-session-id"):
                self._session_id = response.headers["mcp-session-id"]
            if response.status_code >= 400:
                raise McpError(f"MCP HTTP {response.status_code}")
            if "id" not in payload:
                return None
            content_type = response.headers.get("content-type", "")
            if "text/event-stream" in content_type:
                return self._parse_sse(response.text, payload["id"])
            try:
                data: object = response.json()
            except ValueError as exc:
                raise McpError("MCP HTTP returned invalid JSON") from exc
            if isinstance(data, list):
                for item_value in cast(list[object], data):
                    item = _json_object(item_value)
                    if item.get("id") == payload["id"]:
                        return item
                raise McpError("MCP HTTP response id mismatch")
            data_object = _json_object(data)
            if data_object.get("id") != payload["id"]:
                raise McpError("MCP HTTP response id mismatch")
            return data_object

    @staticmethod
    def _parse_sse(text: str, request_id: object) -> dict[str, Any]:
        """_parse_sse：MCP 客户端：stdio(newline JSON-RPC) 与 HTTP(JSON / SSE)的内部辅助操作。

        Args:
            text: 文本内容。（str）
            request_id: 参数。（object）

        Returns:
            dict[str, Any]。
        """
        for line in text.splitlines():
            if not line.startswith("data:"):
                continue
            raw = line[5:].strip()
            if not raw:
                continue
            try:
                message = _json_object(json.loads(raw))
            except ValueError:
                continue
            if message.get("id") == request_id:
                return message
        raise McpError("MCP SSE response missing matching JSON-RPC message")

    async def _request(self, method: str, params: dict[str, Any]) -> dict[str, Any]:
        """_request：MCP 客户端：stdio(newline JSON-RPC) 与 HTTP(JSON / SSE)的内部辅助操作。

        Args:
            method: 参数。（str）
            params: 参数。（dict[str, Any]）

        Returns:
            dict[str, Any]。
        """
        self._next_id += 1
        response = await self._post(
            {
                "jsonrpc": "2.0",
                "id": self._next_id,
                "method": method,
                "params": params,
            }
        )
        if response is None:
            raise McpError("MCP HTTP response missing")
        if "error" in response:
            raise McpError("MCP HTTP server returned error")
        return _json_object(response.get("result"))

    async def _notify(self, method: str, params: dict[str, Any] | None = None) -> None:
        """_notify：MCP 客户端：stdio(newline JSON-RPC) 与 HTTP(JSON / SSE)的内部辅助操作。

        Args:
            method: 参数。（str）
            params: 参数。（dict[str, Any] | None）

        Returns:
            None。
        """
        await self._post(
            {"jsonrpc": "2.0", "method": method, "params": params or {}}
        )

    async def initialize(self) -> None:
        """initialize：实现MCP 客户端：stdio(newline JSON-RPC) 与 HTTP(JSON / SSE)对应逻辑。

        Returns:
            None。
        """
        await self._request(
            "initialize",
            {
                "protocolVersion": "2024-11-05",
                "capabilities": {},
                "clientInfo": {"name": "Inari", "version": "0.1.0"},
            },
        )
        await self._notify("notifications/initialized")

    async def list_tools(self) -> list[McpRemoteTool]:
        """list_tools：实现MCP 客户端：stdio(newline JSON-RPC) 与 HTTP(JSON / SSE)对应逻辑。

        Returns:
            list[McpRemoteTool]。
        """
        result = await self._request("tools/list", {})
        return _parse_tools(result)

    async def call_tool(
        self, name: str, arguments: dict[str, Any]
    ) -> tuple[bool, str]:
        """call_tool：实现MCP 客户端：stdio(newline JSON-RPC) 与 HTTP(JSON / SSE)对应逻辑。

        Args:
            name: 名称。（str）
            arguments: 参数对象。（dict[str, Any]）

        Returns:
            tuple[bool, str]。
        """
        result = await self._request(
            "tools/call", {"name": name, "arguments": arguments}
        )
        return _parse_call_result(result)

    async def close(self) -> None:
        """close：实现MCP 客户端：stdio(newline JSON-RPC) 与 HTTP(JSON / SSE)对应逻辑。

        Returns:
            None。
        """
        await self._client.aclose()
