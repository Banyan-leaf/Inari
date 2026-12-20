#!/usr/bin/env python3
"""管理台概览、审计、usage、任务和验收报告查询用例。"""

from __future__ import annotations

from datetime import datetime, timezone
import json
import logging

from ports.admin_repository import AdminObservabilityRepository, JsonObject
from ports.tools import ToolRegistryAdminPort
from shared.admin_settings import AdminSettings
from shared.embedding_settings import EmbeddingSettings
from shared.llm_settings import DeepSeekSettings
from shared.tool_settings import ToolSettings
from units.AdminUnit.mcp_service import McpAdminService

logger = logging.getLogger(__name__)


class ObservabilityAdminService:
    """只读管理台查询和本地验收报告读取。"""

    def __init__(
        self,
        *,
        admin_repository: AdminObservabilityRepository | None,
        tool_manager: ToolRegistryAdminPort | None,
        mcp_admin: McpAdminService,
        graph_enabled: bool,
        embedding_settings: EmbeddingSettings | None,
        deepseek_settings: DeepSeekSettings | None,
        tool_settings: ToolSettings,
        admin_settings: AdminSettings,
    ) -> None:
        self._admin_repository = admin_repository
        self._tool_manager = tool_manager
        self._mcp_admin = mcp_admin
        self._graph_enabled = graph_enabled
        self._embedding_settings = embedding_settings
        self._deepseek_settings = deepseek_settings
        self._tool_settings = tool_settings
        self._admin_settings = admin_settings

    def _repo(self) -> AdminObservabilityRepository:
        if self._admin_repository is None:
            raise RuntimeError("admin repository unavailable")
        return self._admin_repository

    async def overview(self) -> JsonObject:
        data = await self._repo().overview()
        inventory = (
            self._tool_manager.tool_inventory()
            if self._tool_manager is not None
            else []
        )
        data["runtime"] = {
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
            "graph_enabled": self._graph_enabled,
            "tools_enabled": self._tool_settings.enabled,
            "tool_count": len(inventory),
            "mcp_servers": await self._mcp_admin.servers(),
            "generated_at": datetime.now(timezone.utc).isoformat(),
        }
        return data

    async def jobs(self, limit: int = 50) -> JsonObject:
        return await self._repo().list_jobs(limit)

    async def approvals(
        self, status: str | None = None, limit: int = 100
    ) -> list[JsonObject]:
        return await self._repo().list_approvals(status, limit)

    async def tool_audit(self, limit: int = 100) -> list[JsonObject]:
        return await self._repo().recent_tool_audit(limit)

    async def usage(self, days: int = 7) -> JsonObject:
        return await self._repo().usage_summary(days)

    async def admin_audit(self, limit: int = 100) -> list[JsonObject]:
        return await self._repo().recent_admin_audit(limit)

    async def evaluation(self) -> JsonObject:
        paths = {
            "memory_report": self._admin_settings.eval_report_path,
            "acceptance_report": self._admin_settings.acceptance_report_path,
        }
        loaded: JsonObject = {}
        available = False
        for key, path in paths.items():
            try:
                with open(path, "r", encoding="utf-8") as handle:
                    loaded[key] = json.load(handle)
                available = True
            except FileNotFoundError:
                loaded[key] = None
            except Exception as exc:  # noqa: BLE001 - optional local report
                logger.warning(
                    "admin evaluation report read failed: %s",
                    type(exc).__name__,
                )
                loaded[key] = None
        return {
            "available": available,
            "path": paths["memory_report"],
            "report": loaded.get("memory_report"),
            "acceptance_path": paths["acceptance_report"],
            "acceptance": loaded.get("acceptance_report"),
        }
