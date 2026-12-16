#!/usr/bin/env python3
"""本地 stdio MCP mock server，仅用于 Inari 工具链测试。"""

from __future__ import annotations

import json
import sys


def send(payload: dict) -> None:
    sys.stdout.write(json.dumps(payload, ensure_ascii=False) + "\n")
    sys.stdout.flush()


def main() -> None:
    for line in sys.stdin:
        line = line.strip()
        if not line:
            continue
        try:
            message = json.loads(line)
        except ValueError:
            continue
        if not isinstance(message, dict):
            continue
        request_id = message.get("id")
        method = message.get("method")
        if request_id is None:
            continue
        try:
            if method == "initialize":
                result = {
                    "protocolVersion": "2024-11-05",
                    "capabilities": {"tools": {}},
                    "serverInfo": {"name": "mock", "version": "0.1.0"},
                }
            elif method == "tools/list":
                result = {
                    "tools": [
                        {
                            "name": "mock_echo",
                            "description": "echo text",
                            "inputSchema": {
                                "type": "object",
                                "properties": {"text": {"type": "string"}},
                                "required": ["text"],
                                "additionalProperties": False,
                            },
                            "annotations": {"readOnlyHint": True},
                        },
                        {
                            "name": "mock_write",
                            "description": "write demo",
                            "inputSchema": {
                                "type": "object",
                                "properties": {"text": {"type": "string"}},
                                "additionalProperties": False,
                            },
                            "annotations": {"destructiveHint": True},
                        },
                    ]
                }
            elif method == "tools/call":
                params = message.get("params") or {}
                name = params.get("name")
                arguments = params.get("arguments") or {}
                if name == "mock_echo":
                    result = {
                        "content": [
                            {
                                "type": "text",
                                "text": f"echo:{arguments.get('text', '')}",
                            }
                        ],
                        "isError": False,
                    }
                elif name == "mock_write":
                    result = {
                        "content": [
                            {
                                "type": "text",
                                "text": f"wrote:{arguments.get('text', '')}",
                            }
                        ],
                        "isError": False,
                    }
                else:
                    result = {
                        "content": [{"type": "text", "text": "unknown tool"}],
                        "isError": True,
                    }
            else:
                send(
                    {
                        "jsonrpc": "2.0",
                        "id": request_id,
                        "error": {"code": -32601, "message": "method not found"},
                    }
                )
                continue
            send({"jsonrpc": "2.0", "id": request_id, "result": result})
        except Exception as exc:
            send(
                {
                    "jsonrpc": "2.0",
                    "id": request_id,
                    "error": {"code": -32603, "message": type(exc).__name__},
                }
            )


if __name__ == "__main__":
    main()
