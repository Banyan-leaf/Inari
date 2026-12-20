#!/usr/bin/env python3
# Inari · 外部 MCP server 配置（JSON 文件或内联 JSON）
# 文件：system/shared/mcp_settings.py
# 版本：随 Inari 仓库统一管理
# 依赖：dataclasses, json, os, pathlib, typing
# 联动：被 adapters.driven.mcp.client, composition.bootstrap, composition.runtime, tests.integration.test_mcp_transport, tests.unit.test_mcp_settings, units.McpUnit.service 等 导入
# 层级：Shared — 配置与公共设施
"""外部 MCP server 配置（JSON 文件或内联 JSON）。"""

from __future__ import annotations

from dataclasses import dataclass, field
import json
import os
from pathlib import Path
from typing import Any, Literal

_MCP_TRANSPORTS = {"stdio", "http"}


# ============================================================================
# 1. 主要实现
# ============================================================================
def _env_bool(name: str, default: bool) -> bool:
    """_env_bool：外部 MCP server 配置（JSON 文件或内联 JSON）的内部辅助操作。

    Args:
        name: 名称。（str）
        default: 参数。（bool）

    Returns:
        bool。
    """
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    normalized = raw.strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    raise RuntimeError(f"{name} must be a boolean")


@dataclass(frozen=True, slots=True)
class McpServerConfig:
    """McpServerConfig：外部 MCP server 配置（JSON 文件或内联 JSON）。"""
    name: str
    transport: Literal["stdio", "http"]
    command: tuple[str, ...] = ()
    url: str | None = None
    cwd: str | None = None
    env: dict[str, str] = field(default_factory=dict, repr=False)
    headers: dict[str, str] = field(default_factory=dict, repr=False)
    enabled: bool = True
    timeout_seconds: float = 30.0
    admin_only: bool = False
    allowed_scopes: tuple[str, ...] = ("group", "private")
    allowed_tools: tuple[str, ...] = ()


@dataclass(frozen=True, slots=True)
class McpSettings:
    """McpSettings：外部 MCP server 配置（JSON 文件或内联 JSON）。"""
    enabled: bool = True
    servers: tuple[McpServerConfig, ...] = ()
    reconnect_interval_seconds: float = 60.0

    @classmethod
    def from_env(cls) -> "McpSettings":
        """from_env：实现外部 MCP server 配置（JSON 文件或内联 JSON）对应逻辑。

        Returns:
            'McpSettings'。
        """
        enabled = _env_bool("MCP_ENABLED", True)
        raw = os.getenv("MCP_SERVERS_JSON", "").strip()
        file_path = os.getenv("MCP_SERVERS_FILE", "").strip()
        if not raw and file_path:
            try:
                raw = Path(file_path).read_text(encoding="utf-8")
            except OSError as exc:
                raise RuntimeError(f"MCP_SERVERS_FILE unreadable: {file_path}") from exc
        reconnect_raw = os.getenv("MCP_RECONNECT_INTERVAL_SECONDS", "60").strip() or "60"
        try:
            reconnect_interval = float(reconnect_raw)
        except ValueError as exc:
            raise RuntimeError("MCP_RECONNECT_INTERVAL_SECONDS must be a number") from exc
        if reconnect_interval <= 0:
            raise RuntimeError("MCP_RECONNECT_INTERVAL_SECONDS must be positive")
        if not raw:
            return cls(
                enabled=enabled,
                servers=(),
                reconnect_interval_seconds=reconnect_interval,
            )
        try:
            data = json.loads(raw)
        except ValueError as exc:
            raise RuntimeError("MCP server config must be valid JSON") from exc
        if not isinstance(data, list):
            raise RuntimeError("MCP server config must be a JSON array")
        servers = tuple(_parse_server(item) for item in data)
        names = [server.name for server in servers]
        if len(names) != len(set(names)):
            raise RuntimeError("MCP server names must be unique")
        return cls(
            enabled=enabled,
            servers=servers,
            reconnect_interval_seconds=reconnect_interval,
        )


def _parse_server(item: object) -> McpServerConfig:
    """_parse_server：外部 MCP server 配置（JSON 文件或内联 JSON）的内部辅助操作。

    Args:
        item: 参数。（object）

    Returns:
        McpServerConfig。
    """
    if not isinstance(item, dict):
        raise RuntimeError("each MCP server entry must be an object")
    name = str(item.get("name") or "").strip()
    if not name:
        raise RuntimeError("MCP server name is required")
    transport = str(item.get("transport") or "").strip().lower()
    if transport not in _MCP_TRANSPORTS:
        raise RuntimeError(f"MCP server {name}: transport must be stdio or http")
    timeout_raw = item.get("timeout_seconds", 30.0)
    try:
        timeout = float(timeout_raw)
    except (TypeError, ValueError) as exc:
        raise RuntimeError(f"MCP server {name}: timeout_seconds must be a number") from exc
    if timeout <= 0:
        raise RuntimeError(f"MCP server {name}: timeout_seconds must be positive")

    command_raw = item.get("command") or []
    if not isinstance(command_raw, list) or not all(isinstance(v, str) for v in command_raw):
        raise RuntimeError(f"MCP server {name}: command must be a string array")
    command = tuple(v for v in command_raw if v)
    url = item.get("url")
    if url is not None and not isinstance(url, str):
        raise RuntimeError(f"MCP server {name}: url must be a string")
    if transport == "stdio" and not command:
        raise RuntimeError(f"MCP server {name}: stdio command is required")
    if transport == "http" and not (url or "").strip():
        raise RuntimeError(f"MCP server {name}: http url is required")

    cwd_raw = item.get("cwd")
    if cwd_raw is not None and not isinstance(cwd_raw, str):
        raise RuntimeError(f"MCP server {name}: cwd must be a string")
    cwd = cwd_raw.strip() if isinstance(cwd_raw, str) and cwd_raw.strip() else None
    env = _string_map(item.get("env"), f"MCP server {name}: env")
    headers = _string_map(item.get("headers"), f"MCP server {name}: headers")
    allowed_scopes_raw = item.get("allowed_scopes") or ["group", "private"]
    if not isinstance(allowed_scopes_raw, list) or not set(allowed_scopes_raw) <= {"group", "private"}:
        raise RuntimeError(f"MCP server {name}: allowed_scopes must be group/private")
    allowed_tools_raw = item.get("allowed_tools") or []
    if not isinstance(allowed_tools_raw, list):
        raise RuntimeError(f"MCP server {name}: allowed_tools must be an array")
    return McpServerConfig(
        name=name,
        transport=transport,  # type: ignore[arg-type]
        command=command,
        url=url.strip() if isinstance(url, str) else None,
        cwd=cwd,
        env=env,
        headers=headers,
        enabled=bool(item.get("enabled", True)),
        timeout_seconds=timeout,
        admin_only=bool(item.get("admin_only", False)),
        allowed_scopes=tuple(str(v) for v in allowed_scopes_raw),
        allowed_tools=tuple(str(v) for v in allowed_tools_raw if str(v).strip()),
    )


def parse_mcp_server(item: object) -> McpServerConfig:
    """Parse one MCP server config object (also used by the M4 console)."""
    return _parse_server(item)


def mcp_server_to_dict(server: McpServerConfig) -> dict[str, Any]:
    """Serialize a server config for persistence; this may contain secrets."""
    return {
        "name": server.name,
        "transport": server.transport,
        "command": list(server.command),
        "url": server.url,
        "cwd": server.cwd,
        "env": dict(server.env),
        "headers": dict(server.headers),
        "enabled": server.enabled,
        "timeout_seconds": server.timeout_seconds,
        "admin_only": server.admin_only,
        "allowed_scopes": list(server.allowed_scopes),
        "allowed_tools": list(server.allowed_tools),
    }


def _string_map(value: object, label: str) -> dict[str, str]:
    """_string_map：外部 MCP server 配置（JSON 文件或内联 JSON）的内部辅助操作。

    Args:
        value: 参数。（object）
        label: 参数。（str）

    Returns:
        dict[str, str]。
    """
    if value is None:
        return {}
    if not isinstance(value, dict) or not all(
        isinstance(key, str) and isinstance(val, str) for key, val in value.items()
    ):
        raise RuntimeError(f"{label} must be an object of strings")
    return {str(key): str(val) for key, val in value.items()}
