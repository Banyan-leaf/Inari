#!/usr/bin/env python3
"""管理台稳定配置快照、差异和回滚用例。"""

from __future__ import annotations

import hashlib
import json
from typing import cast

from ports.admin_repository import AdminRepositoryPort, JsonObject
from ports.audit import AuditPort
from ports.mcp import McpAdminPort
from ports.tools import ToolRegistryAdminPort
from shared.embedding_settings import EmbeddingSettings
from shared.graph_settings import GraphSettings
from shared.llm_settings import DeepSeekSettings
from shared.tool_settings import ToolSettings
from units.AdminUnit.mcp_service import McpAdminService
from units.AdminUnit.tool_service import ToolAdminService


class ConfigAdminService:
    """构造无密钥稳定配置，并维护可回滚快照。"""

    def __init__(
        self,
        *,
        admin_repository: AdminRepositoryPort | None,
        tool_manager: ToolRegistryAdminPort | None,
        mcp_unit: McpAdminPort | None,
        mcp_admin: McpAdminService,
        tool_admin: ToolAdminService,
        embedding_settings: EmbeddingSettings | None,
        deepseek_settings: DeepSeekSettings | None,
        graph_settings: GraphSettings,
        tool_settings: ToolSettings,
        prompts: dict[str, str],
        audit_service: AuditPort,
    ) -> None:
        self._admin_repository = admin_repository
        self._tool_manager = tool_manager
        self._mcp_unit = mcp_unit
        self._mcp_admin = mcp_admin
        self._tool_admin = tool_admin
        self._embedding_settings = embedding_settings
        self._deepseek_settings = deepseek_settings
        self._graph_settings = graph_settings
        self._tool_settings = tool_settings
        self._prompts = prompts
        self._audit_service = audit_service

    def _repo(self) -> AdminRepositoryPort:
        if self._admin_repository is None:
            raise RuntimeError("admin repository unavailable")
        return self._admin_repository

    async def payload(
        self, mcp_servers: list[JsonObject] | None = None
    ) -> JsonObject:
        stable_mcp = (
            self._mcp_unit.stable_config(mcp_servers)
            if self._mcp_unit is not None
            else []
        )
        return {
            "chat_model": (
                self._deepseek_settings.chat_model
                if self._deepseek_settings is not None
                else None
            ),
            "utility_model": (
                self._deepseek_settings.utility_model
                if self._deepseek_settings is not None
                else None
            ),
            "embedding": (
                f"{self._embedding_settings.model}/{self._embedding_settings.dimension}d"
                if self._embedding_settings is not None
                else "keyword-only"
            ),
            "graph_enabled": bool(self._graph_settings.enabled),
            "tool_settings": self._tool_settings_payload(),
            "mcp": stable_mcp,
            "mcp_env_servers": [
                item for item in stable_mcp if item.get("source") == "env"
            ],
            "mcp_db_servers": (
                await self._mcp_unit.snapshot_db_servers()
                if self._mcp_unit is not None
                else []
            ),
            "tool_toggles": {
                str(item["name"]): bool(item["enabled"])
                for item in (
                    self._tool_manager.tool_inventory()
                    if self._tool_manager is not None
                    else []
                )
            },
            "tool_policies": (
                await self._admin_repository.list_tool_policies()
                if self._admin_repository is not None
                else []
            ),
            "prompt_hashes": {
                name: hashlib.sha256(value.encode("utf-8")).hexdigest()[:16]
                for name, value in self._prompts.items()
            },
        }

    async def config(self) -> JsonObject:
        return {"config": await self.payload(await self._mcp_admin.servers())}

    async def versions(self, limit: int = 20) -> list[JsonObject]:
        return await self._repo().list_config_snapshots(limit)

    async def create_snapshot(self, actor: str = "web-admin") -> JsonObject:
        payload = await self.payload(await self._mcp_admin.servers())
        canonical = json.dumps(
            payload,
            ensure_ascii=False,
            sort_keys=True,
            separators=(",", ":"),
        )
        version_hash = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        snapshot = await self._repo().insert_config_snapshot(
            version_hash=version_hash,
            payload=payload,
            actor=actor,
        )
        await self._audit_service.record_admin(
            actor=actor,
            action="config_snapshot",
            target=version_hash,
            status="ok",
            detail={"version_hash": version_hash},
        )
        return snapshot

    async def diff(self, snapshot_id: int) -> JsonObject:
        snapshot = await self._repo().get_config_snapshot(snapshot_id)
        if snapshot is None:
            raise ValueError("config snapshot not found")
        current = await self.payload(await self._mcp_admin.servers())
        raw_payload = snapshot.get("payload")
        old_payload = (
            cast(JsonObject, raw_payload)
            if isinstance(raw_payload, dict)
            else {}
        )
        changed = sorted(
            key
            for key in set(old_payload) | set(current)
            if old_payload.get(key) != current.get(key)
        )
        return {
            "snapshot_id": snapshot_id,
            "version_hash": snapshot.get("version_hash"),
            "changed": changed,
            "snapshot": old_payload,
            "current": current,
        }

    async def rollback(
        self, snapshot_id: int, actor: str = "web-admin"
    ) -> JsonObject:
        repo = self._repo()
        snapshot = await repo.get_config_snapshot(snapshot_id)
        if snapshot is None:
            raise ValueError("config snapshot not found")
        raw_payload = snapshot.get("payload")
        payload = (
            cast(JsonObject, raw_payload)
            if isinstance(raw_payload, dict)
            else {}
        )
        if "tool_toggles" not in payload or "tool_policies" not in payload:
            raise ValueError("snapshot does not contain rollbackable tool settings")
        if self._tool_manager is None:
            raise RuntimeError("tool manager unavailable")
        raw_toggles = payload.get("tool_toggles")
        toggles = (
            {
                str(name): bool(enabled)
                for name, enabled in cast(dict[object, object], raw_toggles).items()
            }
            if isinstance(raw_toggles, dict)
            else {}
        )
        raw_policies = payload.get("tool_policies")
        policies = (
            [
                cast(JsonObject, item)
                for item in cast(list[object], raw_policies)
                if isinstance(item, dict)
            ]
            if isinstance(raw_policies, list)
            else []
        )
        await repo.replace_tool_toggles(
            toggles, actor
        )
        await repo.replace_tool_policies(
            policies, actor
        )
        restored = ["tool_toggles", "tool_policies"]
        raw_db_servers = payload.get("mcp_db_servers")
        if isinstance(raw_db_servers, list):
            db_servers = [
                cast(JsonObject, item)
                for item in cast(list[object], raw_db_servers)
                if isinstance(item, dict)
            ]
            await repo.replace_mcp_servers(db_servers, actor)
            if self._mcp_unit is not None:
                await self._mcp_unit.reload()
            restored.append("mcp_db_servers")
        await self._tool_admin.reload_toggles()
        await self._tool_admin.reload_policies()
        await self._audit_service.record_admin(
            actor=actor,
            action="config_rollback",
            target=f"snapshot:{snapshot_id}",
            status="ok",
            detail={"restored": restored},
        )
        return {
            "snapshot_id": snapshot_id,
            "version_hash": snapshot.get("version_hash"),
            "restored": restored,
        }

    def _tool_settings_payload(self) -> JsonObject:
        settings = self._tool_settings
        return {
            "enabled": settings.enabled,
            "max_tool_rounds": settings.max_tool_rounds,
            "max_calls_per_round": settings.max_calls_per_round,
            "total_max_calls": settings.total_max_calls,
            "tool_timeout_seconds": settings.tool_timeout_seconds,
            "total_timeout_seconds": settings.total_timeout_seconds,
            "approval_timeout_seconds": settings.approval_timeout_seconds,
            "dangerous_approval_timeout_seconds": (
                settings.dangerous_approval_timeout_seconds
            ),
            "max_result_chars": settings.max_result_chars,
            "rate_limit_per_minute": settings.rate_limit_per_minute,
            "allowed_tools": sorted(settings.allowed_tools),
        }
