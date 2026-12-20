#!/usr/bin/env python3
# Inari · MCP 单元：连接/重连外部 server、配置管理、健康状态与 schema 缓存
# 文件：system/units/McpUnit/service.py
# 版本：随 Inari 仓库统一管理
# 依赖：asyncio, datetime, hashlib, json, logging, os, ports.mcp, re, shared.mcp_settings, shared.tool_settings, time, typing, units.ToolUnit.external, units.ToolUnit.manager, units.ToolUnit.metadata 等
# 联动：被 composition.runtime, tests.unit.test_admin_runtime, units.AdminUnit.service 导入
# 层级：L2 — 业务单元
"""MCP 单元：连接/重连外部 server、配置管理、健康状态与 schema 缓存。"""

from __future__ import annotations

import asyncio
import logging
import os
import re
import time
from typing import Any, cast

from typing import Callable
from ports.admin_repository import McpRegistryRepository
from ports.mcp import McpClient
from ports.tools import ToolRegistryAdminPort
from shared.mcp_settings import McpServerConfig, McpSettings, parse_mcp_server
from shared.tool_settings import ToolSettings
from units.ToolUnit.external import ExternalMcpTool
from units.ToolUnit.metadata import load_tool_overrides

logger = logging.getLogger(__name__)
JsonObject = dict[str, Any]


def _json_object(value: object) -> JsonObject:
    """Normalize an untrusted JSON mapping at the adapter boundary."""
    if not isinstance(value, dict):
        return {}
    return {
        str(key): item
        for key, item in cast(dict[object, Any], value).items()
    }


# ============================================================================
# 1. 主要实现
# ============================================================================
class McpUnit:
    """McpUnit：MCP 单元：连接/重连外部 server、配置管理、健康状态与 schema 缓存。"""
    def __init__(
        self,
        *,
        tool_manager: ToolRegistryAdminPort,
        admin_repository: McpRegistryRepository,
        mcp_settings: McpSettings,
        tool_settings: ToolSettings,
        client_factory: Callable[[McpServerConfig], McpClient],
    ) -> None:
        """初始化实例。"""
        self._tool_manager = tool_manager
        self._admin_repository = admin_repository
        self._mcp_settings = mcp_settings
        self._tool_settings = tool_settings
        self._client_factory = client_factory
        self._tool_overrides = load_tool_overrides()
        self._clients: list[McpClient] = []
        self._lock = asyncio.Lock()
        self._next_reconnect = 0.0

    async def startup(self) -> None:
        """startup：实现MCP 单元：连接/重连外部 server、配置管理、健康状态与 schema 缓存对应逻辑。

        Returns:
            None。
        """
        if not self._tool_settings.enabled:
            return
        configs = await self._effective_servers()
        await self._connect(configs)

    async def _effective_servers(self) -> list[McpServerConfig]:
        """_effective_servers：MCP 单元：连接/重连外部 server、配置管理、健康状态与 schema 缓存的内部辅助操作。

        Returns:
            list[McpServerConfig]。
        """
        if not self._tool_settings.enabled or not self._mcp_settings.enabled:
            return []
        servers = list(self._mcp_settings.servers)
        seen = {server.name for server in servers}
        try:
            rows = await self._admin_repository.list_mcp_server_rows()
        except Exception:
            logger.exception("failed to load database MCP servers")
            rows = []
        for row in rows:
            name = str(row["name"])
            if name in seen:
                logger.warning("database MCP server conflicts with env config; ignored: %s", name)
                continue
            payload = _json_object(row.get("config"))
            payload["name"] = name
            payload["enabled"] = bool(row.get("enabled", True))
            try:
                payload["env"] = self._resolve_secret_refs(payload.get("env"))
                payload["headers"] = self._resolve_secret_refs(payload.get("headers"))
                cfg = parse_mcp_server(payload)
            except Exception as exc:  # noqa: BLE001
                logger.warning("database MCP server ignored name=%s error=%s", name, type(exc).__name__)
                continue
            seen.add(name)
            servers.append(cfg)
        return [server for server in servers if server.enabled]

    async def _connect(self, servers: list[McpServerConfig]) -> None:
        """_connect：MCP 单元：连接/重连外部 server、配置管理、健康状态与 schema 缓存的内部辅助操作。

        Args:
            servers: 参数。（list[McpServerConfig]）

        Returns:
            None。
        """
        if not self._tool_settings.enabled or not self._mcp_settings.enabled:
            return
        self._tool_overrides = load_tool_overrides()
        for server in servers:
            if not server.enabled:
                continue
            client: McpClient | None = None
            try:
                client = self._client_factory(server)
                await client.initialize()
                remote_tools = await client.list_tools()
                registered = 0
                cache_rows: list[dict[str, Any]] = []
                for remote_tool in remote_tools:
                    if server.allowed_tools and remote_tool.name not in server.allowed_tools:
                        continue
                    try:
                        tool = ExternalMcpTool(
                            client=client,
                            server=server,
                            remote=remote_tool,
                            metadata_overrides=self._tool_overrides,
                        )
                        self._tool_manager.register(tool)
                        registered += 1
                        schema = remote_tool.input_schema or {}
                        import hashlib
                        import json
                        cache_rows.append(
                            {
                                "original_name": remote_tool.name,
                                "exposed_name": tool.manifest.name,
                                "description": remote_tool.description or remote_tool.name,
                                "schema": schema,
                                "schema_hash": hashlib.sha1(
                                    json.dumps(schema, ensure_ascii=False, sort_keys=True).encode("utf-8")
                                ).hexdigest(),
                                "enabled": True,
                                "admin_only": server.admin_only,
                            }
                        )
                    except Exception as exc:  # noqa: BLE001
                        logger.warning(
                            "MCP tool skipped server=%s tool=%s error=%s",
                            server.name,
                            remote_tool.name,
                            type(exc).__name__,
                        )
                if registered:
                    self._clients.append(client)
                    logger.info("MCP server ready: %s transport=%s tools=%s", server.name, server.transport, registered)
                    await self._admin_repository.record_mcp_server_status(
                        name=server.name, status="ok", error=None, tool_count=registered
                    )
                    await self._admin_repository.replace_mcp_tools(server.name, cache_rows)
                else:
                    await client.close()
                    logger.warning("MCP server %s exposed no usable tools", server.name)
                    await self._admin_repository.record_mcp_server_status(
                        name=server.name, status="empty", error=None, tool_count=0
                    )
                    await self._admin_repository.replace_mcp_tools(server.name, [])
            except Exception as exc:  # noqa: BLE001
                logger.warning("MCP server %s unavailable: %s", server.name, type(exc).__name__)
                if client is not None:
                    await client.close()
                await self._admin_repository.record_mcp_server_status(
                    name=server.name, status="error", error=type(exc).__name__, tool_count=0
                )

    async def reload(self) -> None:
        """reload：实现MCP 单元：连接/重连外部 server、配置管理、健康状态与 schema 缓存对应逻辑。

        Returns:
            None。
        """
        async with self._lock:
            for client in self._clients:
                try:
                    await client.close()
                except Exception:
                    pass
            self._clients.clear()
            self._tool_manager.remove_tools_by_source("mcp")
            self._tool_manager.reset_mcp_circuits()
            await self._connect(await self._effective_servers())

    async def maybe_reconnect(self) -> None:
        """maybe_reconnect：实现MCP 单元：连接/重连外部 server、配置管理、健康状态与 schema 缓存对应逻辑。

        Returns:
            None。
        """
        if not self._mcp_settings.enabled:
            return
        now = time.monotonic()
        if now < self._next_reconnect:
            return
        unhealthy = self._tool_manager.mcp_unhealthy_servers()
        if not unhealthy:
            statuses = await self._admin_repository.list_mcp_server_statuses()
            unhealthy = {
                name
                for name, status in statuses.items()
                if status.get("last_status") in {"error", "empty"}
            }
        self._next_reconnect = now + self._mcp_settings.reconnect_interval_seconds
        if not unhealthy:
            return
        logger.warning("reconnecting unhealthy MCP servers: %s", sorted(unhealthy))
        await self.reload()

    async def close(self) -> None:
        """close：实现MCP 单元：连接/重连外部 server、配置管理、健康状态与 schema 缓存对应逻辑。

        Returns:
            None。
        """
        for client in self._clients:
            try:
                await client.close()
            except Exception:
                pass
        self._clients.clear()

    @staticmethod
    def _masked_url(url: str | None) -> str | None:
        """_masked_url：MCP 单元：连接/重连外部 server、配置管理、健康状态与 schema 缓存的内部辅助操作。

        Args:
            url: 参数。（str | None）

        Returns:
            str | None。
        """
        if not url:
            return url
        from urllib.parse import urlsplit, urlunsplit

        parts = urlsplit(url)
        host = parts.hostname or ""
        port = f":{parts.port}" if parts.port else ""
        return urlunsplit((parts.scheme, host + port, parts.path, "<redacted>" if parts.query else "", ""))

    @staticmethod
    def _resolve_secret_refs(values: object) -> dict[str, str]:
        """_resolve_secret_refs：MCP 单元：连接/重连外部 server、配置管理、健康状态与 schema 缓存的内部辅助操作。

        Args:
            values: 参数。（object）

        Returns:
            dict[str, str]。
        """
        if not isinstance(values, dict):
            return {}
        resolved: dict[str, str] = {}
        for key, value in cast(dict[object, object], values).items():
            text = str(value)
            if text.startswith("env:"):
                var_name = text[4:]
                env_value = os.environ.get(var_name)
                if env_value is None:
                    raise ValueError(f"missing secret environment variable: {var_name}")
                resolved[str(key)] = env_value
            else:
                resolved[str(key)] = text
        return resolved

    @staticmethod
    def _validate_secret_refs(values: object, label: str) -> None:
        """_validate_secret_refs：MCP 单元：连接/重连外部 server、配置管理、健康状态与 schema 缓存的内部辅助操作。

        Args:
            values: 参数。（object）
            label: 参数。（str）

        Returns:
            None。
        """
        if not isinstance(values, dict):
            return
        sensitive = re.compile(r"(key|token|secret|password|authorization|cookie)", re.I)
        for key, value in cast(dict[object, object], values).items():
            if sensitive.search(str(key)) and not str(value).startswith("env:"):
                raise ValueError(f"{label}.{key} must use an env:VARIABLE secret reference")

    @staticmethod
    def _is_sensitive_key(key: str) -> bool:
        """_is_sensitive_key：MCP 单元：连接/重连外部 server、配置管理、健康状态与 schema 缓存的内部辅助操作。

        Args:
            key: 参数。（str）

        Returns:
            bool。
        """
        return bool(re.search(r"(key|token|secret|password|authorization|cookie)", key, re.I))

    async def servers(self) -> list[JsonObject]:
        """servers：实现MCP 单元：连接/重连外部 server、配置管理、健康状态与 schema 缓存对应逻辑。

        Returns:
            list[dict]。
        """
        repo = self._admin_repository
        rows = await repo.list_mcp_server_rows()
        statuses = await repo.list_mcp_server_statuses()
        env_servers = {server.name: server for server in self._mcp_settings.servers}
        result: list[JsonObject] = [
            self._mask_server(server, "env")
            for server in self._mcp_settings.servers
        ]
        for row in rows:
            if row["name"] in env_servers:
                continue
            payload = _json_object(row.get("config"))
            payload["name"] = row["name"]
            payload["enabled"] = bool(row.get("enabled", True))
            try:
                result.append(self._mask_server(parse_mcp_server(payload), "database", row))
            except Exception:
                continue
        for item in result:
            status = statuses.get(item["name"], {})
            item["last_status"] = status.get("last_status", "unknown")
            item["last_error"] = status.get("last_error")
            item["last_checked_at"] = status.get("last_checked_at")
        return sorted(result, key=lambda item: item["name"])

    def _mask_server(
        self,
        server: McpServerConfig,
        source: str,
        meta: JsonObject | None = None,
    ) -> JsonObject:
        """_mask_server：MCP 单元：连接/重连外部 server、配置管理、健康状态与 schema 缓存的内部辅助操作。

        Args:
            server: 参数。（McpServerConfig）
            source: 参数。（str）
            meta: 参数。（dict | None）

        Returns:
            dict。
        """
        inventory = self._tool_manager.tool_inventory()
        return {
            "name": server.name,
            "source": source,
            "editable": source == "database",
            "transport": server.transport,
            "command": list(server.command),
            "url": self._masked_url(server.url),
            "env_keys": sorted(server.env),
            "header_keys": sorted(server.headers),
            "enabled": server.enabled,
            "timeout_seconds": server.timeout_seconds,
            "admin_only": server.admin_only,
            "allowed_scopes": list(server.allowed_scopes),
            "allowed_tools": list(server.allowed_tools),
            "registered_tools": [
                item["name"]
                for item in inventory
                if item.get("server") == server.name
            ],
            "updated_by": (meta or {}).get("updated_by"),
            "updated_at": (meta or {}).get("updated_at"),
        }

    async def save_server(
        self, payload: JsonObject, actor: str = "web-admin"
    ) -> JsonObject:
        """save_server：实现MCP 单元：连接/重连外部 server、配置管理、健康状态与 schema 缓存对应逻辑。

        Args:
            payload: 参数。（dict）
            actor: 参数。（str）

        Returns:
            dict。
        """
        repo = self._admin_repository
        name = str(payload.get("name") or "").strip()
        if not name:
            raise ValueError("name is required")
        if name in {server.name for server in self._mcp_settings.servers}:
            raise ValueError("server name is managed by environment config")
        rows = {row["name"]: row for row in await repo.list_mcp_server_rows()}
        existing = rows.get(name)
        merged: JsonObject = dict(payload)
        if existing is not None:
            old = _json_object(existing.get("config"))
            if "enabled" not in merged:
                merged["enabled"] = bool(existing.get("enabled", True))
            for field in ("env", "headers"):
                if field not in merged and field in old:
                    merged[field] = old[field]
                elif isinstance(merged.get(field), dict):
                    new_map = _json_object(merged.get(field))
                    old_map = _json_object(old.get(field))
                    merged[field] = {
                        str(key): old_map.get(str(key), "") if value == "***" else str(value)
                        for key, value in new_map.items()
                    }
        self._validate_secret_refs(merged.get("env"), "env")
        self._validate_secret_refs(merged.get("headers"), "headers")
        try:
            cfg = parse_mcp_server(merged)
        except Exception as exc:
            raise ValueError(str(exc)) from exc
        if cfg.transport == "http" and cfg.url:
            from urllib.parse import urlsplit

            parts = urlsplit(cfg.url)
            if parts.username or parts.password or parts.query:
                raise ValueError("MCP URL must not contain credentials or query parameters; use env: secret references")
        from shared.mcp_settings import mcp_server_to_dict

        await repo.upsert_mcp_server(
            name=cfg.name, config=mcp_server_to_dict(cfg), enabled=cfg.enabled, actor=actor
        )
        await self.reload()
        await repo.record_admin_audit(
            actor=actor,
            action="mcp_server_save",
            target=cfg.name,
            status="ok",
            detail={"transport": cfg.transport, "enabled": cfg.enabled, "created": existing is None},
        )
        return next(
            (item for item in await self.servers() if item["name"] == cfg.name),
            JsonObject(),
        )

    async def delete_server(
        self, name: str, actor: str = "web-admin"
    ) -> JsonObject:
        """delete_server：实现MCP 单元：连接/重连外部 server、配置管理、健康状态与 schema 缓存对应逻辑。

        Args:
            name: 名称。（str）
            actor: 参数。（str）

        Returns:
            dict。
        """
        repo = self._admin_repository
        if name in {server.name for server in self._mcp_settings.servers}:
            raise ValueError("server name is managed by environment config")
        if not await repo.delete_mcp_server(name):
            raise ValueError("MCP server not found")
        await self.reload()
        await repo.record_admin_audit(
            actor=actor, action="mcp_server_delete", target=name, status="ok", detail={}
        )
        return {"name": name, "deleted": True}

    async def toggle_server(
        self, name: str, enabled: bool, actor: str = "web-admin"
    ) -> JsonObject:
        """toggle_server：实现MCP 单元：连接/重连外部 server、配置管理、健康状态与 schema 缓存对应逻辑。

        Args:
            name: 名称。（str）
            enabled: 参数。（bool）
            actor: 参数。（str）

        Returns:
            dict。
        """
        repo = self._admin_repository
        if name in {server.name for server in self._mcp_settings.servers}:
            raise ValueError("server name is managed by environment config")
        if not await repo.set_mcp_server_enabled(name, bool(enabled), actor):
            raise ValueError("MCP server not found")
        await self.reload()
        if not enabled:
            await repo.record_mcp_server_status(name=name, status="disabled", error=None, tool_count=0)
        await repo.record_admin_audit(
            actor=actor,
            action="mcp_server_toggle",
            target=name,
            status="ok",
            detail={"enabled": bool(enabled)},
        )
        return next(
            (item for item in await self.servers() if item["name"] == name),
            JsonObject(),
        )

    async def refresh(self, actor: str = "web-admin") -> JsonObject:
        """refresh：实现MCP 单元：连接/重连外部 server、配置管理、健康状态与 schema 缓存对应逻辑。

        Args:
            actor: 参数。（str）

        Returns:
            dict。
        """
        await self.reload()
        await self._admin_repository.record_admin_audit(
            actor=actor, action="mcp_refresh", target="all", status="ok", detail={}
        )
        return {
            "servers": await self.servers(),
            "tools": self._tool_manager.tool_inventory(),
        }

    @staticmethod
    def stable_config(
        servers: list[dict[str, Any]] | None = None,
    ) -> list[dict[str, Any]]:
        """stable_config：实现MCP 单元：连接/重连外部 server、配置管理、健康状态与 schema 缓存对应逻辑。

        Args:
            servers: 参数。（list[dict] | None）

        Returns:
            list[dict]。
        """
        fields = (
            "name", "source", "transport", "command", "url", "env_keys",
            "header_keys", "enabled", "timeout_seconds", "admin_only",
            "allowed_scopes", "allowed_tools",
        )
        return [{key: server.get(key) for key in fields} for server in (servers or [])]

    async def snapshot_db_servers(self) -> list[dict[str, Any]]:
        """snapshot_db_servers：实现MCP 单元：连接/重连外部 server、配置管理、健康状态与 schema 缓存对应逻辑。

        Returns:
            list[dict]。
        """
        result: list[dict[str, Any]] = []
        for row in await self._admin_repository.list_mcp_server_rows():
            config = _json_object(row.get("config"))
            for field in ("env", "headers"):
                mapping = config.get(field)
                if not isinstance(mapping, dict):
                    continue
                normalized_mapping = _json_object(cast(object, mapping))
                config[field] = {
                    str(key): (
                        "<redacted>"
                        if self._is_sensitive_key(str(key)) and not str(value).startswith("env:")
                        else str(value)
                    )
                    for key, value in normalized_mapping.items()
                }
            result.append(
                {
                    "name": row["name"],
                    "config": config,
                    "enabled": bool(row.get("enabled", True)),
                }
            )
        return result
