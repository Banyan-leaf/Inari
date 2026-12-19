#!/usr/bin/env python3
# Inari · 管理台应用服务：查询、记忆/MCP/策略/配置/图谱/审批操作编排
# 文件：system/units/AdminUnit/service.py
# 版本：随 Inari 仓库统一管理
# 依赖：datetime, hashlib, json, logging, ports.memory, shared.admin_settings, typing, units.AuditUnit.service, units.McpUnit.service, uuid
# 联动：被 composition.runtime 导入
# 层级：L2 — 业务单元
"""管理台应用服务：查询、记忆/MCP/策略/配置/图谱/审批操作编排。"""

from __future__ import annotations

from datetime import datetime, timezone
import logging
from typing import Any
from uuid import UUID

from ports.memory import MemoryScope
from shared.admin_settings import AdminSettings
from units.AuditUnit.service import AuditService
from units.McpUnit.service import McpUnit

logger = logging.getLogger(__name__)


# ============================================================================
# 1. 主要实现
# ============================================================================
class AdminService:
    """AdminService：管理台应用服务：查询、记忆/MCP/策略/配置/图谱/审批操作编排。"""
    def __init__(
        self,
        *,
        pool: Any,
        memory_store: Any,
        admin_repository: Any,
        tool_manager: Any,
        mcp_unit: McpUnit | None,
        graph_repository: Any,
        graph_enabled: bool,
        embedding_provider: Any,
        embedding_settings: Any,
        deepseek_settings: Any,
        graph_settings: Any,
        tool_settings: Any,
        admin_settings: AdminSettings,
        chat_system_prompt: str,
        extraction_prompt: str,
        rewrite_prompt: str,
        summary_prompt: str,
        graph_prompt: str,
        responder: Any,
        approve_tool_with_resume: Any,
        deny_tool: Any,
        messenger: Any,
        audit_service: AuditService,
    ) -> None:
        """初始化实例。"""
        self._pool = pool
        self._memory_store = memory_store
        self._admin_repository = admin_repository
        self._tool_manager = tool_manager
        self._mcp_unit = mcp_unit
        self._graph_repository = graph_repository
        self._graph_enabled = bool(graph_enabled)
        self._embedding_provider = embedding_provider
        self._embedding_settings = embedding_settings
        self._deepseek_settings = deepseek_settings
        self._graph_settings = graph_settings
        self._tool_settings = tool_settings
        self._admin_settings = admin_settings
        self._chat_system_prompt = chat_system_prompt
        self._extraction_prompt = extraction_prompt
        self._rewrite_prompt = rewrite_prompt
        self._summary_prompt = summary_prompt
        self._graph_prompt = graph_prompt
        self._responder = responder
        self._approve_tool_with_resume = approve_tool_with_resume
        self._deny_tool = deny_tool
        self._messenger = messenger
        self._audit_service = audit_service

    def _admin_repo(self) -> Any:
        """_admin_repo：管理台应用服务：查询、记忆/MCP/策略/配置/图谱/审批操作编排的内部辅助操作。

        Returns:
            Any。
        """
        if self._admin_repository is None:
            raise RuntimeError("admin repository unavailable")
        return self._admin_repository


    async def admin_overview(self) -> dict:
        """admin_overview：实现管理台应用服务：查询、记忆/MCP/策略/配置/图谱/审批操作编排对应逻辑。

        Returns:
            dict。
        """
        data = await self._admin_repo().overview()
        inventory = (
            self._tool_manager.tool_inventory() if self._tool_manager is not None else []
        )
        mcp_servers = await self.admin_mcp_servers()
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
            "mcp_servers": mcp_servers,
            "generated_at": datetime.now(timezone.utc).isoformat(),
        }
        return data


    async def admin_memories(
        self,
        *,
        scope: str | None = None,
        subject_user_id: str | None = None,
        include_inactive: bool = False,
        limit: int = 100,
    ) -> list[dict]:
        """admin_memories：实现管理台应用服务：查询、记忆/MCP/策略/配置/图谱/审批操作编排对应逻辑。

        Args:
            scope: 记忆作用域。（str | None）
            subject_user_id: 参数。（str | None）
            include_inactive: 参数。（bool）
            limit: 参数。（int）

        Returns:
            list[dict]。
        """
        scope_type = scope_id = None
        if scope:
            parsed = MemoryScope.parse(scope)
            scope_type, scope_id = parsed.type, parsed.id
        return await self._admin_repo().list_memories(
            scope_type=scope_type,
            scope_id=scope_id,
            subject_user_id=subject_user_id,
            include_inactive=include_inactive,
            limit=limit,
        )


    async def admin_update_memory(
        self, *, scope: str, memory_id: str, content: str, actor: str = "web-admin"
    ) -> dict:
        """管理台直接修正记忆内容、重算向量并重排图重建。"""

        store = self._memory_store
        if store is None:
            raise RuntimeError("memory store unavailable")
        parsed_scope = MemoryScope.parse(scope)
        normalized_id = UUID(memory_id)
        clean = " ".join(str(content).split()).strip()
        if not clean:
            raise ValueError("content is required")
        existing = await store.get_memory(parsed_scope, normalized_id)
        if existing is None:
            raise ValueError("memory not found")
        embedding = None
        model = None
        if self._embedding_provider is not None:
            vectors = await self._embedding_provider.embed([clean])
            if not vectors:
                raise RuntimeError("embedding failed")
            embedding = vectors[0]
            model = getattr(self._embedding_provider, "model", None)
        record = await store.update_memory_content(
            parsed_scope,
            normalized_id,
            clean,
            embedding=embedding,
            embedding_model=model,
            metadata_patch={"corrected": True, "corrected_by": actor},
        )
        if record is None:
            raise RuntimeError("memory update failed")
        graph_requeued = False
        if self._graph_enabled and self._graph_repository is not None:
            try:
                graph_requeued = await self._graph_repository.reset_memory_graph(
                    parsed_scope,
                    normalized_id,
                    max_attempts=getattr(
                        self._graph_settings, "extract_max_attempts", 5
                    ),
                )
            except Exception:
                logger.exception("admin memory graph requeue failed")
        await self._audit_service.record_admin(
            actor=actor,
            action="memory_update",
            target=f"{scope}:{memory_id}",
            status="ok",
            detail={
                "updated": True,
                "embedding_updated": embedding is not None,
                "graph_requeued": graph_requeued,
            },
        )
        return {
            "updated": True,
            "embedding_updated": embedding is not None,
            "graph_requeued": graph_requeued,
        }

    async def admin_user_aliases(
        self, *, subject_user_id: str | None = None, q: str | None = None, limit: int = 100
    ) -> list[dict]:
        store = self._memory_store
        if store is None:
            raise RuntimeError("memory store unavailable")
        rows = await store.list_user_aliases(
            subject_user_id=subject_user_id, q=q, limit=limit
        )
        return [
            {
                **row,
                "created_at": row["created_at"].isoformat()
                if hasattr(row.get("created_at"), "isoformat")
                else row.get("created_at"),
                "updated_at": row["updated_at"].isoformat()
                if hasattr(row.get("updated_at"), "isoformat")
                else row.get("updated_at"),
            }
            for row in rows
        ]

    async def admin_save_alias(
        self, *, alias: str, subject_user_id: str, actor: str = "web-admin"
    ) -> dict:
        store = self._memory_store
        if store is None:
            raise RuntimeError("memory store unavailable")
        row = await store.upsert_user_alias(
            alias=alias, subject_user_id=subject_user_id, source="manual"
        )
        row = {
            **row,
            "created_at": row["created_at"].isoformat()
            if hasattr(row.get("created_at"), "isoformat")
            else row.get("created_at"),
            "updated_at": row["updated_at"].isoformat()
            if hasattr(row.get("updated_at"), "isoformat")
            else row.get("updated_at"),
        }
        await self._audit_service.record_admin(
            actor=actor,
            action="alias_save",
            target=f"{subject_user_id}:{alias}",
            status="ok",
            detail={"subject_user_id": subject_user_id, "alias": alias},
        )
        return row

    async def admin_delete_alias(
        self, *, alias: str, subject_user_id: str, actor: str = "web-admin"
    ) -> dict:
        store = self._memory_store
        if store is None:
            raise RuntimeError("memory store unavailable")
        deleted = await store.deactivate_user_alias(
            alias=alias, subject_user_id=subject_user_id
        )
        await self._audit_service.record_admin(
            actor=actor,
            action="alias_delete",
            target=f"{subject_user_id}:{alias}",
            status="ok" if deleted else "not_found",
            detail={"deleted": deleted},
        )
        return {"deleted": deleted}

    async def admin_jobs(self, limit: int = 50) -> dict:
        """admin_jobs：实现管理台应用服务：查询、记忆/MCP/策略/配置/图谱/审批操作编排对应逻辑。

        Args:
            limit: 参数。（int）

        Returns:
            dict。
        """
        return await self._admin_repo().list_jobs(limit)


    async def admin_tool_approvals(
        self, status: str | None = None, limit: int = 100
    ) -> list[dict]:
        """admin_tool_approvals：实现管理台应用服务：查询、记忆/MCP/策略/配置/图谱/审批操作编排对应逻辑。

        Args:
            status: 参数。（str | None）
            limit: 参数。（int）

        Returns:
            list[dict]。
        """
        return await self._admin_repo().list_approvals(status, limit)


    async def admin_tool_audit(self, limit: int = 100) -> list[dict]:
        """admin_tool_audit：实现管理台应用服务：查询、记忆/MCP/策略/配置/图谱/审批操作编排对应逻辑。

        Args:
            limit: 参数。（int）

        Returns:
            list[dict]。
        """
        return await self._admin_repo().recent_tool_audit(limit)


    async def admin_usage(self, days: int = 7) -> dict:
        """admin_usage：实现管理台应用服务：查询、记忆/MCP/策略/配置/图谱/审批操作编排对应逻辑。

        Args:
            days: 参数。（int）

        Returns:
            dict。
        """
        return await self._admin_repo().usage_summary(days)


    async def admin_admin_audit(self, limit: int = 100) -> list[dict]:
        """admin_admin_audit：实现管理台应用服务：查询、记忆/MCP/策略/配置/图谱/审批操作编排对应逻辑。

        Args:
            limit: 参数。（int）

        Returns:
            list[dict]。
        """
        return await self._admin_repo().recent_admin_audit(limit)


    async def admin_tools(self) -> dict:
        """admin_tools：实现管理台应用服务：查询、记忆/MCP/策略/配置/图谱/审批操作编排对应逻辑。

        Returns:
            dict。
        """
        return {
            "tools": (
                self._tool_manager.tool_inventory()
                if self._tool_manager is not None
                else []
            ),
            "mcp_servers": await self.admin_mcp_servers(),
            "policies": await self._admin_repo().list_tool_policies(),
        }


    async def admin_evaluation(self) -> dict:
        """admin_evaluation：实现管理台应用服务：查询、记忆/MCP/策略/配置/图谱/审批操作编排对应逻辑。

        Returns:
            dict。
        """
        import json

        paths = {
            "memory_report": self._admin_settings.eval_report_path,
            "acceptance_report": self._admin_settings.acceptance_report_path,
        }
        loaded: dict[str, object] = {}
        available = False
        for key, path in paths.items():
            try:
                with open(path, "r", encoding="utf-8") as handle:
                    loaded[key] = json.load(handle)
                available = True
            except FileNotFoundError:
                loaded[key] = None
            except Exception as exc:  # noqa: BLE001
                logger.warning(
                    "admin evaluation report read failed: %s", type(exc).__name__
                )
                loaded[key] = None
        memory_report = loaded.get("memory_report")
        return {
            "available": available,
            "path": paths["memory_report"],
            "report": memory_report,
            "acceptance_path": paths["acceptance_report"],
            "acceptance": loaded.get("acceptance_report"),
        }


    async def admin_deactivate_memory(
        self, *, scope: str, memory_id: str, actor: str = "web-admin"
    ) -> dict:
        """admin_deactivate_memory：实现管理台应用服务：查询、记忆/MCP/策略/配置/图谱/审批操作编排对应逻辑。

        Args:
            scope: 记忆作用域。（str）
            memory_id: 参数。（str）
            actor: 参数。（str）

        Returns:
            dict。
        """
        store = self._memory_store
        if store is None:
            raise RuntimeError("memory store unavailable")
        parsed_scope = MemoryScope.parse(scope)
        normalized_id = UUID(memory_id)
        deactivated = await store.deactivate_memory(parsed_scope, normalized_id)
        await self._audit_service.record_admin(
            actor=actor,
            action="memory_deactivate",
            target=f"{scope}:{memory_id}",
            status="ok" if deactivated else "not_found",
            detail={"deactivated": deactivated},
        )
        return {"deactivated": deactivated}


    async def admin_set_tool_enabled(
        self, *, tool_name: str, enabled: bool, actor: str = "web-admin"
    ) -> dict:
        """admin_set_tool_enabled：实现管理台应用服务：查询、记忆/MCP/策略/配置/图谱/审批操作编排对应逻辑。

        Args:
            tool_name: 工具名称。（str）
            enabled: 参数。（bool）
            actor: 参数。（str）

        Returns:
            dict。
        """
        if self._tool_manager is None:
            raise RuntimeError("tool manager unavailable")
        self._tool_manager.set_tool_enabled(tool_name, bool(enabled))
        await self._admin_repo().set_tool_toggle(tool_name, bool(enabled), actor)
        await self._audit_service.record_admin(
            actor=actor,
            action="tool_toggle",
            target=tool_name,
            status="ok",
            detail={"enabled": bool(enabled)},
        )
        inventory = self._tool_manager.tool_inventory()
        tool = next((item for item in inventory if item["name"] == tool_name), None)
        return {"tool": tool}


    async def _config_payload(self, mcp_servers: list[dict] | None = None) -> dict:
        """_config_payload：管理台应用服务：查询、记忆/MCP/策略/配置/图谱/审批操作编排的内部辅助操作。

        Args:
            mcp_servers: 参数。（list[dict] | None）

        Returns:
            dict。
        """
        import hashlib

        def digest(value: str) -> str:
            return hashlib.sha256(value.encode("utf-8")).hexdigest()[:16]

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
            "tool_settings": {
                "enabled": self._tool_settings.enabled,
                "max_tool_rounds": self._tool_settings.max_tool_rounds,
                "max_calls_per_round": self._tool_settings.max_calls_per_round,
                "total_max_calls": self._tool_settings.total_max_calls,
                "tool_timeout_seconds": self._tool_settings.tool_timeout_seconds,
                "total_timeout_seconds": self._tool_settings.total_timeout_seconds,
                "approval_timeout_seconds": self._tool_settings.approval_timeout_seconds,
                "dangerous_approval_timeout_seconds": self._tool_settings.dangerous_approval_timeout_seconds,
                "max_result_chars": self._tool_settings.max_result_chars,
                "rate_limit_per_minute": self._tool_settings.rate_limit_per_minute,
                "allowed_tools": sorted(self._tool_settings.allowed_tools),
            },
            "mcp": self._mcp_unit.stable_config(mcp_servers) if self._mcp_unit else [],
            "mcp_env_servers": [
                item
                for item in (self._mcp_unit.stable_config(mcp_servers) if self._mcp_unit else [])
                if item.get("source") == "env"
            ],
            "mcp_db_servers": await self._mcp_unit.snapshot_db_servers()
            if self._mcp_unit is not None
            else [],
            "tool_toggles": {
                item["name"]: bool(item["enabled"])
                for item in (
                    self._tool_manager.tool_inventory()
                    if self._tool_manager is not None
                    else []
                )
            },
            "tool_policies": (
                await self._admin_repo().list_tool_policies()
                if self._admin_repository is not None
                else []
            ),
            "prompt_hashes": {
                "chat": digest(self._chat_system_prompt),
                "extraction": digest(self._extraction_prompt),
                "rewrite": digest(self._rewrite_prompt),
                "summary": digest(self._summary_prompt),
                "graph": digest(self._graph_prompt),
            },
        }

    async def admin_config(self) -> dict:
        """admin_config：实现管理台应用服务：查询、记忆/MCP/策略/配置/图谱/审批操作编排对应逻辑。

        Returns:
            dict。
        """
        return {"config": await self._config_payload(await self.admin_mcp_servers())}


    async def admin_config_versions(self, limit: int = 20) -> list[dict]:
        """admin_config_versions：实现管理台应用服务：查询、记忆/MCP/策略/配置/图谱/审批操作编排对应逻辑。

        Args:
            limit: 参数。（int）

        Returns:
            list[dict]。
        """
        return await self._admin_repo().list_config_snapshots(limit)


    async def admin_create_config_snapshot(self, actor: str = "web-admin") -> dict:
        """admin_create_config_snapshot：实现管理台应用服务：查询、记忆/MCP/策略/配置/图谱/审批操作编排对应逻辑。

        Args:
            actor: 参数。（str）

        Returns:
            dict。
        """
        import hashlib
        import json

        payload = await self._config_payload(await self.admin_mcp_servers())
        canonical = json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":"))
        version_hash = hashlib.sha256(canonical.encode("utf-8")).hexdigest()
        snapshot = await self._admin_repo().insert_config_snapshot(
            version_hash=version_hash, payload=payload, actor=actor
        )
        await self._audit_service.record_admin(
            actor=actor,
            action="config_snapshot",
            target=version_hash,
            status="ok",
            detail={"version_hash": version_hash},
        )
        return snapshot


    async def admin_approve_tool(
        self,
        approval_id: str,
        actor: str = "web-admin",
        confirmation_code: str | None = None,
    ) -> dict:
        """admin_approve_tool：实现管理台应用服务：查询、记忆/MCP/策略/配置/图谱/审批操作编排对应逻辑。

        Args:
            approval_id: 参数。（str）
            actor: 参数。（str）
            confirmation_code: 参数。（str | None）

        Returns:
            dict。
        """
        decision = await self._approve_tool_with_resume(
            approval_id, actor, confirmation_code
        )
        resumed = False
        delivered = False
        if decision.resume_request is not None:
            try:
                resumed_reply = await self._responder.respond(decision.resume_request)
                delivered = await self._messenger.send_to_scope(
                    decision.resume_request.scope, resumed_reply
                )
                resumed = True
            except Exception:
                logger.exception("web tool approval resume failed")
        success = decision.reply.startswith("已批准")
        await self._audit_service.record_admin(
            actor=actor,
            action="tool_approve",
            target=approval_id,
            status="ok" if success else "error",
            detail={
                "resumed": resumed,
                "delivered": delivered,
                "reply": decision.reply,
            },
        )
        return {
            "reply": decision.reply,
            "resumed": resumed,
            "delivered": delivered,
        }


    async def admin_deny_tool(
        self, approval_id: str, actor: str = "web-admin"
    ) -> dict:
        """admin_deny_tool：实现管理台应用服务：查询、记忆/MCP/策略/配置/图谱/审批操作编排对应逻辑。

        Args:
            approval_id: 参数。（str）
            actor: 参数。（str）

        Returns:
            dict。
        """
        reply = await self._deny_tool(approval_id, actor)
        await self._audit_service.record_admin(
            actor=actor,
            action="tool_deny",
            target=approval_id,
            status="ok" if reply.startswith("已拒绝") else "error",
            detail={"reply": reply},
        )
        return {"reply": reply}

    async def admin_mcp_servers(self) -> list[dict]:
        """admin_mcp_servers：实现管理台应用服务：查询、记忆/MCP/策略/配置/图谱/审批操作编排对应逻辑。

        Returns:
            list[dict]。
        """
        if self._mcp_unit is None:
            return []
        return await self._mcp_unit.servers()


    async def admin_save_mcp_server(self, payload: dict, actor: str = "web-admin") -> dict:
        """admin_save_mcp_server：实现管理台应用服务：查询、记忆/MCP/策略/配置/图谱/审批操作编排对应逻辑。

        Args:
            payload: 参数。（dict）
            actor: 参数。（str）

        Returns:
            dict。
        """
        if self._mcp_unit is None:
            raise RuntimeError("MCP service unavailable")
        return await self._mcp_unit.save_server(payload, actor)


    async def admin_delete_mcp_server(self, name: str, actor: str = "web-admin") -> dict:
        """admin_delete_mcp_server：实现管理台应用服务：查询、记忆/MCP/策略/配置/图谱/审批操作编排对应逻辑。

        Args:
            name: 名称。（str）
            actor: 参数。（str）

        Returns:
            dict。
        """
        if self._mcp_unit is None:
            raise RuntimeError("MCP service unavailable")
        return await self._mcp_unit.delete_server(name, actor)


    async def admin_toggle_mcp_server(
        self, name: str, enabled: bool, actor: str = "web-admin"
    ) -> dict:
        """admin_toggle_mcp_server：实现管理台应用服务：查询、记忆/MCP/策略/配置/图谱/审批操作编排对应逻辑。

        Args:
            name: 名称。（str）
            enabled: 参数。（bool）
            actor: 参数。（str）

        Returns:
            dict。
        """
        if self._mcp_unit is None:
            raise RuntimeError("MCP service unavailable")
        return await self._mcp_unit.toggle_server(name, enabled, actor)


    async def admin_refresh_mcp(self, actor: str = "web-admin") -> dict:
        """admin_refresh_mcp：实现管理台应用服务：查询、记忆/MCP/策略/配置/图谱/审批操作编排对应逻辑。

        Args:
            actor: 参数。（str）

        Returns:
            dict。
        """
        if self._mcp_unit is None:
            raise RuntimeError("MCP service unavailable")
        return await self._mcp_unit.refresh(actor)


    async def _reload_tool_policies(self) -> None:
        """_reload_tool_policies：管理台应用服务：查询、记忆/MCP/策略/配置/图谱/审批操作编排的内部辅助操作。

        Returns:
            None。
        """
        if self._tool_manager is None or self._admin_repository is None:
            return
        self._tool_manager.set_tool_policies(
            await self._admin_repository.list_tool_policies()
        )


    async def admin_tool_policies(self) -> list[dict]:
        """admin_tool_policies：实现管理台应用服务：查询、记忆/MCP/策略/配置/图谱/审批操作编排对应逻辑。

        Returns:
            list[dict]。
        """
        return await self._admin_repo().list_tool_policies()


    async def admin_set_tool_policy(
        self, payload: dict, actor: str = "web-admin"
    ) -> dict:
        """admin_set_tool_policy：实现管理台应用服务：查询、记忆/MCP/策略/配置/图谱/审批操作编排对应逻辑。

        Args:
            payload: 参数。（dict）
            actor: 参数。（str）

        Returns:
            dict。
        """
        if not isinstance(payload, dict):
            raise ValueError("payload must be an object")
        scope_type = str(payload.get("scope_type") or "").strip()
        if scope_type not in {"global", "group", "private", "user"}:
            raise ValueError("scope_type must be global/group/private/user")
        scope_id = str(payload.get("scope_id") or "").strip()
        if scope_type == "global" and not scope_id:
            scope_id = "*"
        if not scope_id:
            raise ValueError("scope_id is required")
        tool_name = str(payload.get("tool_name") or "").strip()
        if not tool_name:
            raise ValueError("tool_name is required")
        if self._tool_manager is None or self._tool_manager.get_tool(tool_name) is None:
            raise ValueError("unknown tool")
        decision = str(payload.get("decision") or "").strip()
        if decision not in {"allow", "deny"}:
            raise ValueError("decision must be allow or deny")
        require_approval = payload.get("require_approval")
        if require_approval is not None and not isinstance(require_approval, bool):
            raise ValueError("require_approval must be boolean or null")
        rate_limit = payload.get("rate_limit_per_minute")
        if rate_limit is not None:
            try:
                rate_limit = int(rate_limit)
            except (TypeError, ValueError) as exc:
                raise ValueError("rate_limit_per_minute must be an integer or null") from exc
            if rate_limit < 0:
                raise ValueError("rate_limit_per_minute must be >= 0")
        repo = self._admin_repo()
        await repo.upsert_tool_policy(
            scope_type=scope_type,
            scope_id=scope_id,
            tool_name=tool_name,
            decision=decision,
            require_approval=require_approval,
            rate_limit_per_minute=rate_limit,
            actor=actor,
        )
        await self._reload_tool_policies()
        await self._audit_service.record_admin(
            actor=actor,
            action="tool_policy_save",
            target=f"{scope_type}:{scope_id}:{tool_name}",
            status="ok",
            detail={"decision": decision},
        )
        return {
            "scope_type": scope_type,
            "scope_id": scope_id,
            "tool_name": tool_name,
            "decision": decision,
            "require_approval": require_approval,
            "rate_limit_per_minute": rate_limit,
        }


    async def admin_delete_tool_policy(
        self,
        *,
        scope_type: str,
        scope_id: str,
        tool_name: str,
        actor: str = "web-admin",
    ) -> dict:
        """admin_delete_tool_policy：实现管理台应用服务：查询、记忆/MCP/策略/配置/图谱/审批操作编排对应逻辑。

        Args:
            scope_type: 参数。（str）
            scope_id: 参数。（str）
            tool_name: 工具名称。（str）
            actor: 参数。（str）

        Returns:
            dict。
        """
        if scope_type not in {"global", "group", "private", "user"}:
            raise ValueError("scope_type must be global/group/private/user")
        deleted = await self._admin_repo().delete_tool_policy(
            scope_type, scope_id, tool_name
        )
        if not deleted:
            raise ValueError("tool policy not found")
        await self._reload_tool_policies()
        await self._audit_service.record_admin(
            actor=actor,
            action="tool_policy_delete",
            target=f"{scope_type}:{scope_id}:{tool_name}",
            status="ok",
            detail={},
        )
        return {"deleted": True}


    async def _reload_tool_toggles(self) -> None:
        """_reload_tool_toggles：管理台应用服务：查询、记忆/MCP/策略/配置/图谱/审批操作编排的内部辅助操作。

        Returns:
            None。
        """
        if self._tool_manager is None or self._admin_repository is None:
            return
        self._tool_manager.reset_tool_overrides()
        for tool_name, enabled in (await self._admin_repository.load_tool_toggles()).items():
            if self._tool_manager.get_tool(tool_name) is not None:
                self._tool_manager.set_tool_enabled(tool_name, enabled)


    async def admin_config_diff(self, snapshot_id: int) -> dict:
        """admin_config_diff：实现管理台应用服务：查询、记忆/MCP/策略/配置/图谱/审批操作编排对应逻辑。

        Args:
            snapshot_id: 参数。（int）

        Returns:
            dict。
        """
        snapshot = await self._admin_repo().get_config_snapshot(snapshot_id)
        if snapshot is None:
            raise ValueError("config snapshot not found")
        current = await self._config_payload(await self.admin_mcp_servers())
        old_payload = snapshot.get("payload") or {}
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


    async def admin_rollback_config_snapshot(
        self, snapshot_id: int, actor: str = "web-admin"
    ) -> dict:
        """admin_rollback_config_snapshot：实现管理台应用服务：查询、记忆/MCP/策略/配置/图谱/审批操作编排对应逻辑。

        Args:
            snapshot_id: 参数。（int）
            actor: 参数。（str）

        Returns:
            dict。
        """
        repo = self._admin_repo()
        snapshot = await repo.get_config_snapshot(snapshot_id)
        if snapshot is None:
            raise ValueError("config snapshot not found")
        payload = snapshot.get("payload") or {}
        if "tool_toggles" not in payload or "tool_policies" not in payload:
            raise ValueError("snapshot does not contain rollbackable tool settings")
        if self._tool_manager is None:
            raise RuntimeError("tool manager unavailable")
        await repo.replace_tool_toggles(payload.get("tool_toggles") or {}, actor)
        await repo.replace_tool_policies(payload.get("tool_policies") or [], actor)
        restored = ["tool_toggles", "tool_policies"]
        if "mcp_db_servers" in payload:
            await repo.replace_mcp_servers(payload.get("mcp_db_servers") or [], actor)
            if self._mcp_unit is not None:
                await self._mcp_unit.reload()
            restored.append("mcp_db_servers")
        await self._reload_tool_toggles()
        await self._reload_tool_policies()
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


    async def admin_graph_pending(self, limit: int = 50) -> list[dict]:
        """admin_graph_pending：实现管理台应用服务：查询、记忆/MCP/策略/配置/图谱/审批操作编排对应逻辑。

        Args:
            limit: 参数。（int）

        Returns:
            list[dict]。
        """
        if self._graph_repository is None:
            return []
        return await self._graph_repository.list_pending_relations(limit)


    async def admin_graph_review(
        self,
        relation_id: str,
        *,
        approve: bool,
        actor: str = "web-admin",
    ) -> dict:
        """admin_graph_review：实现管理台应用服务：查询、记忆/MCP/策略/配置/图谱/审批操作编排对应逻辑。

        Args:
            relation_id: 参数。（str）
            approve: 参数。（bool）
            actor: 参数。（str）

        Returns:
            dict。
        """
        if self._graph_repository is None:
            raise RuntimeError("graph repository unavailable")
        reviewed = await self._graph_repository.review_relation(
            UUID(relation_id), approve=bool(approve), reviewer=actor
        )
        await self._audit_service.record_admin(
            actor=actor,
            action="graph_relation_review",
            target=relation_id,
            status="ok" if reviewed else "not_found",
            detail={"approve": bool(approve)},
        )
        return {"reviewed": reviewed, "approve": bool(approve)}


    async def admin_reindex_embeddings(
        self,
        *,
        scope: str | None = None,
        force: bool = False,
        dry_run: bool = False,
        limit: int = 50,
        actor: str = "web-admin",
    ) -> dict:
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
        if self._pool is None:
            raise RuntimeError("database unavailable")
        provider = self._embedding_provider
        if not dry_run and provider is None:
            raise RuntimeError("embedding provider unavailable")
        limit = max(1, min(500, int(limit)))
        conditions = ["is_active"]
        params: list[object] = []
        if scope:
            parsed = MemoryScope.parse(scope)
            params.extend([parsed.type, parsed.id])
            conditions.append(f"scope_type = ${len(params) - 1}")
            conditions.append(f"scope_id = ${len(params)}")
        if not force:
            if self._embedding_settings is None:
                raise RuntimeError("embedding settings unavailable")
            params.extend([self._embedding_settings.model, self._embedding_settings.dimension])
            conditions.append(
                f"(embedding IS NULL OR embedding_model IS DISTINCT FROM ${len(params) - 1} "
                f"OR embedding_dim IS DISTINCT FROM ${len(params)})"
            )
        params.append(limit)
        query = (
            "SELECT id, scope_type, scope_id, content FROM memories "
            f"WHERE {' AND '.join(conditions)} ORDER BY id LIMIT ${len(params)}"
        )
        rows = await self._pool.fetch(query, *params)
        if dry_run:
            result = {"scanned": len(rows), "updated": 0, "dry_run": True}
        else:
            assert provider is not None and self._embedding_settings is not None
            vectors = await provider.embed([str(row["content"]) for row in rows])
            if len(vectors) != len(rows):
                raise RuntimeError("embedding count mismatch")
            updated = 0
            store = self._memory_store
            if store is None:
                raise RuntimeError("memory store unavailable")
            for row, vector in zip(rows, vectors):
                parsed_scope = MemoryScope(type=row["scope_type"], id=row["scope_id"])
                if await store.update_memory_embedding(
                    parsed_scope, row["id"], vector, provider.model
                ):
                    updated += 1
            result = {"scanned": len(rows), "updated": updated, "dry_run": False}
        await self._audit_service.record_admin(
            actor=actor,
            action="memory_reindex",
            target=scope or "all",
            status="ok",
            detail={"scanned": result["scanned"], "updated": result["updated"], "dry_run": dry_run},
        )
        return result
