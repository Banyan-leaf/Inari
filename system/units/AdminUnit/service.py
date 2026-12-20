#!/usr/bin/env python3
# Inari · 管理台应用服务：查询、记忆/MCP/策略/配置/图谱/审批操作编排
# 文件：system/units/AdminUnit/service.py
# 版本：随 Inari 仓库统一管理
# 依赖：datetime, hashlib, json, logging, ports.memory, shared.admin_settings, typing, units.AuditUnit.service, units.McpUnit.service, uuid
# 联动：被 composition.runtime 导入
# 层级：L2 — 业务单元
"""管理台应用服务：查询、记忆/MCP/策略/配置/图谱/审批操作编排。"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from ports.admin_repository import AdminRepositoryPort
from ports.audit import AuditPort
from ports.chat import ChatResponder
from ports.embedding import EmbeddingProvider
from ports.graph import GraphMaintenanceRepository
from ports.mcp import McpAdminPort
from ports.memory import MemoryMaintenanceRepository
from ports.messaging import Messaging
from ports.tools import ToolApprovalDecision, ToolRegistryAdminPort
from shared.admin_settings import AdminSettings
from shared.embedding_settings import EmbeddingSettings
from shared.graph_settings import GraphSettings
from shared.llm_settings import DeepSeekSettings
from shared.tool_settings import ToolSettings
from units.AdminUnit.graph_service import GraphAdminService
from units.AdminUnit.config_service import ConfigAdminService
from units.AdminUnit.mcp_service import McpAdminService
from units.AdminUnit.memory_service import MemoryAdminService
from units.AdminUnit.observability_service import ObservabilityAdminService
from units.AdminUnit.tool_service import ToolAdminService

JsonObject = dict[str, Any]


# ============================================================================
# 1. 主要实现
# ============================================================================
class AdminService:
    """AdminService：管理台应用服务：查询、记忆/MCP/策略/配置/图谱/审批操作编排。"""
    def __init__(
        self,
        *,
        memory_store: MemoryMaintenanceRepository | None,
        admin_repository: AdminRepositoryPort | None,
        tool_manager: ToolRegistryAdminPort | None,
        mcp_unit: McpAdminPort | None,
        graph_repository: GraphMaintenanceRepository | None,
        graph_enabled: bool,
        embedding_provider: EmbeddingProvider | None,
        embedding_settings: EmbeddingSettings | None,
        deepseek_settings: DeepSeekSettings | None,
        graph_settings: GraphSettings,
        tool_settings: ToolSettings,
        admin_settings: AdminSettings,
        chat_system_prompt: str,
        extraction_prompt: str,
        rewrite_prompt: str,
        summary_prompt: str,
        graph_prompt: str,
        responder: ChatResponder,
        approve_tool_with_resume: Callable[
            [str, str, str | None], Awaitable[ToolApprovalDecision]
        ],
        deny_tool: Callable[[str, str], Awaitable[str]],
        messenger: Messaging,
        audit_service: AuditPort,
    ) -> None:
        """初始化实例。"""
        self._memory_admin = MemoryAdminService(
            memory_store=memory_store,
            admin_repository=admin_repository,
            graph_repository=graph_repository,
            graph_enabled=graph_enabled,
            graph_settings=graph_settings,
            embedding_provider=embedding_provider,
            embedding_settings=embedding_settings,
            audit_service=audit_service,
        )
        self._graph_admin = GraphAdminService(
            repository=graph_repository,
            audit_service=audit_service,
        )
        self._mcp_admin = McpAdminService(mcp_unit)
        self._tool_admin = ToolAdminService(
            admin_repository=admin_repository,
            tool_manager=tool_manager,
            mcp_admin=self._mcp_admin,
            responder=responder,
            approve_tool_with_resume=approve_tool_with_resume,
            deny_tool=deny_tool,
            messenger=messenger,
            audit_service=audit_service,
        )
        self._observability_admin = ObservabilityAdminService(
            admin_repository=admin_repository,
            tool_manager=tool_manager,
            mcp_admin=self._mcp_admin,
            graph_enabled=graph_enabled,
            embedding_settings=embedding_settings,
            deepseek_settings=deepseek_settings,
            tool_settings=tool_settings,
            admin_settings=admin_settings,
        )
        self._config_admin = ConfigAdminService(
            admin_repository=admin_repository,
            tool_manager=tool_manager,
            mcp_unit=mcp_unit,
            mcp_admin=self._mcp_admin,
            tool_admin=self._tool_admin,
            embedding_settings=embedding_settings,
            deepseek_settings=deepseek_settings,
            graph_settings=graph_settings,
            tool_settings=tool_settings,
            prompts={
                "chat": chat_system_prompt,
                "extraction": extraction_prompt,
                "rewrite": rewrite_prompt,
                "summary": summary_prompt,
                "graph": graph_prompt,
            },
            audit_service=audit_service,
        )

    async def admin_overview(self) -> JsonObject:
        """admin_overview：实现管理台应用服务：查询、记忆/MCP/策略/配置/图谱/审批操作编排对应逻辑。

        Returns:
            dict。
        """
        return await self._observability_admin.overview()


    async def admin_memories(
        self,
        *,
        scope: str | None = None,
        subject_user_id: str | None = None,
        include_inactive: bool = False,
        limit: int = 100,
    ) -> list[JsonObject]:
        """admin_memories：实现管理台应用服务：查询、记忆/MCP/策略/配置/图谱/审批操作编排对应逻辑。

        Args:
            scope: 记忆作用域。（str | None）
            subject_user_id: 参数。（str | None）
            include_inactive: 参数。（bool）
            limit: 参数。（int）

        Returns:
            list[dict]。
        """
        return await self._memory_admin.list_memories(
            scope=scope,
            subject_user_id=subject_user_id,
            include_inactive=include_inactive,
            limit=limit,
        )


    async def admin_update_memory(
        self, *, scope: str, memory_id: str, content: str, actor: str = "web-admin"
    ) -> JsonObject:
        """管理台直接修正记忆内容、重算向量并重排图重建。"""
        return await self._memory_admin.update_memory(
            scope=scope,
            memory_id=memory_id,
            content=content,
            actor=actor,
        )

    async def admin_user_aliases(
        self, *, subject_user_id: str | None = None, q: str | None = None, limit: int = 100
    ) -> list[JsonObject]:
        return await self._memory_admin.list_aliases(
            subject_user_id=subject_user_id,
            q=q,
            limit=limit,
        )

    async def admin_save_alias(
        self, *, alias: str, subject_user_id: str, actor: str = "web-admin"
    ) -> JsonObject:
        return await self._memory_admin.save_alias(
            alias=alias,
            subject_user_id=subject_user_id,
            actor=actor,
        )

    async def admin_delete_alias(
        self, *, alias: str, subject_user_id: str, actor: str = "web-admin"
    ) -> JsonObject:
        return await self._memory_admin.delete_alias(
            alias=alias,
            subject_user_id=subject_user_id,
            actor=actor,
        )

    async def admin_jobs(self, limit: int = 50) -> JsonObject:
        """admin_jobs：实现管理台应用服务：查询、记忆/MCP/策略/配置/图谱/审批操作编排对应逻辑。

        Args:
            limit: 参数。（int）

        Returns:
            dict。
        """
        return await self._observability_admin.jobs(limit)


    async def admin_tool_approvals(
        self, status: str | None = None, limit: int = 100
    ) -> list[JsonObject]:
        """admin_tool_approvals：实现管理台应用服务：查询、记忆/MCP/策略/配置/图谱/审批操作编排对应逻辑。

        Args:
            status: 参数。（str | None）
            limit: 参数。（int）

        Returns:
            list[dict]。
        """
        return await self._observability_admin.approvals(status, limit)


    async def admin_tool_audit(self, limit: int = 100) -> list[JsonObject]:
        """admin_tool_audit：实现管理台应用服务：查询、记忆/MCP/策略/配置/图谱/审批操作编排对应逻辑。

        Args:
            limit: 参数。（int）

        Returns:
            list[dict]。
        """
        return await self._observability_admin.tool_audit(limit)


    async def admin_usage(self, days: int = 7) -> JsonObject:
        """admin_usage：实现管理台应用服务：查询、记忆/MCP/策略/配置/图谱/审批操作编排对应逻辑。

        Args:
            days: 参数。（int）

        Returns:
            dict。
        """
        return await self._observability_admin.usage(days)


    async def admin_admin_audit(self, limit: int = 100) -> list[JsonObject]:
        """admin_admin_audit：实现管理台应用服务：查询、记忆/MCP/策略/配置/图谱/审批操作编排对应逻辑。

        Args:
            limit: 参数。（int）

        Returns:
            list[dict]。
        """
        return await self._observability_admin.admin_audit(limit)


    async def admin_tools(self) -> JsonObject:
        """admin_tools：实现管理台应用服务：查询、记忆/MCP/策略/配置/图谱/审批操作编排对应逻辑。

        Returns:
            dict。
        """
        return await self._tool_admin.inventory()


    async def admin_evaluation(self) -> JsonObject:
        """admin_evaluation：实现管理台应用服务：查询、记忆/MCP/策略/配置/图谱/审批操作编排对应逻辑。

        Returns:
            dict。
        """
        return await self._observability_admin.evaluation()


    async def admin_deactivate_memory(
        self, *, scope: str, memory_id: str, actor: str = "web-admin"
    ) -> JsonObject:
        """admin_deactivate_memory：实现管理台应用服务：查询、记忆/MCP/策略/配置/图谱/审批操作编排对应逻辑。

        Args:
            scope: 记忆作用域。（str）
            memory_id: 参数。（str）
            actor: 参数。（str）

        Returns:
            dict。
        """
        return await self._memory_admin.deactivate_memory(
            scope=scope,
            memory_id=memory_id,
            actor=actor,
        )


    async def admin_set_tool_enabled(
        self, *, tool_name: str, enabled: bool, actor: str = "web-admin"
    ) -> JsonObject:
        """admin_set_tool_enabled：实现管理台应用服务：查询、记忆/MCP/策略/配置/图谱/审批操作编排对应逻辑。

        Args:
            tool_name: 工具名称。（str）
            enabled: 参数。（bool）
            actor: 参数。（str）

        Returns:
            dict。
        """
        return await self._tool_admin.set_enabled(
            tool_name=tool_name,
            enabled=enabled,
            actor=actor,
        )


    async def admin_config(self) -> JsonObject:
        """admin_config：实现管理台应用服务：查询、记忆/MCP/策略/配置/图谱/审批操作编排对应逻辑。

        Returns:
            dict。
        """
        return await self._config_admin.config()


    async def admin_config_versions(self, limit: int = 20) -> list[JsonObject]:
        """admin_config_versions：实现管理台应用服务：查询、记忆/MCP/策略/配置/图谱/审批操作编排对应逻辑。

        Args:
            limit: 参数。（int）

        Returns:
            list[dict]。
        """
        return await self._config_admin.versions(limit)


    async def admin_create_config_snapshot(self, actor: str = "web-admin") -> JsonObject:
        """admin_create_config_snapshot：实现管理台应用服务：查询、记忆/MCP/策略/配置/图谱/审批操作编排对应逻辑。

        Args:
            actor: 参数。（str）

        Returns:
            dict。
        """
        return await self._config_admin.create_snapshot(actor)


    async def admin_approve_tool(
        self,
        approval_id: str,
        actor: str = "web-admin",
        confirmation_code: str | None = None,
    ) -> JsonObject:
        """admin_approve_tool：实现管理台应用服务：查询、记忆/MCP/策略/配置/图谱/审批操作编排对应逻辑。

        Args:
            approval_id: 参数。（str）
            actor: 参数。（str）
            confirmation_code: 参数。（str | None）

        Returns:
            dict。
        """
        return await self._tool_admin.approve(
            approval_id,
            actor,
            confirmation_code,
        )


    async def admin_deny_tool(
        self, approval_id: str, actor: str = "web-admin"
    ) -> JsonObject:
        """admin_deny_tool：实现管理台应用服务：查询、记忆/MCP/策略/配置/图谱/审批操作编排对应逻辑。

        Args:
            approval_id: 参数。（str）
            actor: 参数。（str）

        Returns:
            dict。
        """
        return await self._tool_admin.deny(approval_id, actor)

    async def admin_mcp_servers(self) -> list[JsonObject]:
        """admin_mcp_servers：实现管理台应用服务：查询、记忆/MCP/策略/配置/图谱/审批操作编排对应逻辑。

        Returns:
            list[dict]。
        """
        return await self._mcp_admin.servers()


    async def admin_save_mcp_server(
        self, payload: JsonObject, actor: str = "web-admin"
    ) -> JsonObject:
        """admin_save_mcp_server：实现管理台应用服务：查询、记忆/MCP/策略/配置/图谱/审批操作编排对应逻辑。

        Args:
            payload: 参数。（dict）
            actor: 参数。（str）

        Returns:
            dict。
        """
        return await self._mcp_admin.save(payload, actor)


    async def admin_delete_mcp_server(
        self, name: str, actor: str = "web-admin"
    ) -> JsonObject:
        """admin_delete_mcp_server：实现管理台应用服务：查询、记忆/MCP/策略/配置/图谱/审批操作编排对应逻辑。

        Args:
            name: 名称。（str）
            actor: 参数。（str）

        Returns:
            dict。
        """
        return await self._mcp_admin.delete(name, actor)


    async def admin_toggle_mcp_server(
        self, name: str, enabled: bool, actor: str = "web-admin"
    ) -> JsonObject:
        """admin_toggle_mcp_server：实现管理台应用服务：查询、记忆/MCP/策略/配置/图谱/审批操作编排对应逻辑。

        Args:
            name: 名称。（str）
            enabled: 参数。（bool）
            actor: 参数。（str）

        Returns:
            dict。
        """
        return await self._mcp_admin.toggle(name, enabled, actor)


    async def admin_refresh_mcp(self, actor: str = "web-admin") -> JsonObject:
        """admin_refresh_mcp：实现管理台应用服务：查询、记忆/MCP/策略/配置/图谱/审批操作编排对应逻辑。

        Args:
            actor: 参数。（str）

        Returns:
            dict。
        """
        return await self._mcp_admin.refresh(actor)


    async def admin_tool_policies(self) -> list[JsonObject]:
        """admin_tool_policies：实现管理台应用服务：查询、记忆/MCP/策略/配置/图谱/审批操作编排对应逻辑。

        Returns:
            list[dict]。
        """
        return await self._tool_admin.policies()


    async def admin_set_tool_policy(
        self, payload: JsonObject, actor: str = "web-admin"
    ) -> JsonObject:
        """admin_set_tool_policy：实现管理台应用服务：查询、记忆/MCP/策略/配置/图谱/审批操作编排对应逻辑。

        Args:
            payload: 参数。（dict）
            actor: 参数。（str）

        Returns:
            dict。
        """
        return await self._tool_admin.set_policy(payload, actor)


    async def admin_delete_tool_policy(
        self,
        *,
        scope_type: str,
        scope_id: str,
        tool_name: str,
        actor: str = "web-admin",
    ) -> JsonObject:
        """admin_delete_tool_policy：实现管理台应用服务：查询、记忆/MCP/策略/配置/图谱/审批操作编排对应逻辑。

        Args:
            scope_type: 参数。（str）
            scope_id: 参数。（str）
            tool_name: 工具名称。（str）
            actor: 参数。（str）

        Returns:
            dict。
        """
        return await self._tool_admin.delete_policy(
            scope_type=scope_type,
            scope_id=scope_id,
            tool_name=tool_name,
            actor=actor,
        )


    async def admin_config_diff(self, snapshot_id: int) -> JsonObject:
        """admin_config_diff：实现管理台应用服务：查询、记忆/MCP/策略/配置/图谱/审批操作编排对应逻辑。

        Args:
            snapshot_id: 参数。（int）

        Returns:
            dict。
        """
        return await self._config_admin.diff(snapshot_id)


    async def admin_rollback_config_snapshot(
        self, snapshot_id: int, actor: str = "web-admin"
    ) -> JsonObject:
        """admin_rollback_config_snapshot：实现管理台应用服务：查询、记忆/MCP/策略/配置/图谱/审批操作编排对应逻辑。

        Args:
            snapshot_id: 参数。（int）
            actor: 参数。（str）

        Returns:
            dict。
        """
        return await self._config_admin.rollback(snapshot_id, actor)


    async def admin_graph_pending(self, limit: int = 50) -> list[JsonObject]:
        """admin_graph_pending：实现管理台应用服务：查询、记忆/MCP/策略/配置/图谱/审批操作编排对应逻辑。

        Args:
            limit: 参数。（int）

        Returns:
            list[dict]。
        """
        return await self._graph_admin.pending(limit)


    async def admin_graph_review(
        self,
        relation_id: str,
        *,
        approve: bool,
        actor: str = "web-admin",
    ) -> JsonObject:
        """admin_graph_review：实现管理台应用服务：查询、记忆/MCP/策略/配置/图谱/审批操作编排对应逻辑。

        Args:
            relation_id: 参数。（str）
            approve: 参数。（bool）
            actor: 参数。（str）

        Returns:
            dict。
        """
        return await self._graph_admin.review(
            relation_id,
            approve=approve,
            actor=actor,
        )


    async def admin_reindex_embeddings(
        self,
        *,
        scope: str | None = None,
        force: bool = False,
        dry_run: bool = False,
        limit: int = 50,
        actor: str = "web-admin",
    ) -> JsonObject:
        """admin_reindex_embeddings：实现管理台应用服务：查询、记忆/MCP/策略/配置/图谱/审批操作编排对应逻辑。

        Args:
            scope: 记忆作用域。（str | None）
            force: 参数。（bool）
            dry_run: 参数。（bool）
            limit: 参数。（int）
            actor: 参数。（str）

        Returns:
            dict。
        """
        return await self._memory_admin.reindex_embeddings(
            scope=scope,
            force=force,
            dry_run=dry_run,
            limit=limit,
            actor=actor,
        )
