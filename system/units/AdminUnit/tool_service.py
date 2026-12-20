#!/usr/bin/env python3
# Inari · 管理台工具、审批与策略用例
# 文件：system/units/AdminUnit/tool_service.py
# 版本：随 Inari 仓库统一管理
# 依赖：ports.admin_repository, ports.audit, ports.chat, ports.messaging, ports.tools, units.AdminUnit.mcp_service
# 联动：被 units.AdminUnit.service 导入
# 层级：L2 — 业务单元
"""管理台工具开关、审批续跑与策略维护用例。"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
import logging

from ports.admin_repository import AdminRepositoryPort, JsonObject
from ports.audit import AuditPort
from ports.chat import ChatResponder
from ports.messaging import Messaging
from ports.tools import ToolApprovalDecision, ToolRegistryAdminPort
from units.AdminUnit.mcp_service import McpAdminService

logger = logging.getLogger(__name__)


class ToolAdminService:
    """工具目录、开关、审批和覆盖策略管理。"""

    def __init__(
        self,
        *,
        admin_repository: AdminRepositoryPort | None,
        tool_manager: ToolRegistryAdminPort | None,
        mcp_admin: McpAdminService,
        responder: ChatResponder,
        approve_tool_with_resume: Callable[
            [str, str, str | None], Awaitable[ToolApprovalDecision]
        ],
        deny_tool: Callable[[str, str], Awaitable[str]],
        messenger: Messaging,
        audit_service: AuditPort,
    ) -> None:
        self._admin_repository = admin_repository
        self._tool_manager = tool_manager
        self._mcp_admin = mcp_admin
        self._responder = responder
        self._approve_tool_with_resume = approve_tool_with_resume
        self._deny_tool = deny_tool
        self._messenger = messenger
        self._audit_service = audit_service

    def _repo(self) -> AdminRepositoryPort:
        if self._admin_repository is None:
            raise RuntimeError("admin repository unavailable")
        return self._admin_repository

    def _manager(self) -> ToolRegistryAdminPort:
        if self._tool_manager is None:
            raise RuntimeError("tool manager unavailable")
        return self._tool_manager

    async def inventory(self) -> JsonObject:
        return {
            "tools": (
                self._tool_manager.tool_inventory()
                if self._tool_manager is not None
                else []
            ),
            "mcp_servers": await self._mcp_admin.servers(),
            "policies": await self._repo().list_tool_policies(),
        }

    async def set_enabled(
        self,
        *,
        tool_name: str,
        enabled: bool,
        actor: str = "web-admin",
    ) -> JsonObject:
        manager = self._manager()
        manager.set_tool_enabled(tool_name, bool(enabled))
        await self._repo().set_tool_toggle(tool_name, bool(enabled), actor)
        await self._audit_service.record_admin(
            actor=actor,
            action="tool_toggle",
            target=tool_name,
            status="ok",
            detail={"enabled": bool(enabled)},
        )
        tool = next(
            (
                item
                for item in manager.tool_inventory()
                if item["name"] == tool_name
            ),
            None,
        )
        return {"tool": tool}

    async def approve(
        self,
        approval_id: str,
        actor: str = "web-admin",
        confirmation_code: str | None = None,
    ) -> JsonObject:
        decision = await self._approve_tool_with_resume(
            approval_id, actor, confirmation_code
        )
        resumed = False
        delivered = False
        if decision.resume_request is not None:
            try:
                resumed_reply = await self._responder.respond(decision.resume_request)
                delivered = await self._messenger.send_to_scope(
                    decision.resume_request.scope,
                    resumed_reply,
                )
                resumed = True
            except Exception:  # noqa: BLE001 - approval remains decided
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

    async def deny(
        self, approval_id: str, actor: str = "web-admin"
    ) -> JsonObject:
        reply = await self._deny_tool(approval_id, actor)
        await self._audit_service.record_admin(
            actor=actor,
            action="tool_deny",
            target=approval_id,
            status="ok" if reply.startswith("已拒绝") else "error",
            detail={"reply": reply},
        )
        return {"reply": reply}

    async def policies(self) -> list[JsonObject]:
        return await self._repo().list_tool_policies()

    async def set_policy(
        self, payload: JsonObject, actor: str = "web-admin"
    ) -> JsonObject:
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
        if self._manager().get_tool(tool_name) is None:
            raise ValueError("unknown tool")
        decision = str(payload.get("decision") or "").strip()
        if decision not in {"allow", "deny"}:
            raise ValueError("decision must be allow or deny")
        require_approval = payload.get("require_approval")
        if require_approval is not None and not isinstance(require_approval, bool):
            raise ValueError("require_approval must be boolean or null")
        rate_limit = self._parse_rate_limit(payload.get("rate_limit_per_minute"))
        await self._repo().upsert_tool_policy(
            scope_type=scope_type,
            scope_id=scope_id,
            tool_name=tool_name,
            decision=decision,
            require_approval=require_approval,
            rate_limit_per_minute=rate_limit,
            actor=actor,
        )
        await self.reload_policies()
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

    async def delete_policy(
        self,
        *,
        scope_type: str,
        scope_id: str,
        tool_name: str,
        actor: str = "web-admin",
    ) -> JsonObject:
        if scope_type not in {"global", "group", "private", "user"}:
            raise ValueError("scope_type must be global/group/private/user")
        if not await self._repo().delete_tool_policy(
            scope_type, scope_id, tool_name
        ):
            raise ValueError("tool policy not found")
        await self.reload_policies()
        await self._audit_service.record_admin(
            actor=actor,
            action="tool_policy_delete",
            target=f"{scope_type}:{scope_id}:{tool_name}",
            status="ok",
            detail={},
        )
        return {"deleted": True}

    async def reload_policies(self) -> None:
        if self._tool_manager is None or self._admin_repository is None:
            return
        self._tool_manager.set_tool_policies(
            await self._admin_repository.list_tool_policies()
        )

    async def reload_toggles(self) -> None:
        if self._tool_manager is None or self._admin_repository is None:
            return
        self._tool_manager.reset_tool_overrides()
        toggles = await self._admin_repository.load_tool_toggles()
        for tool_name, enabled in toggles.items():
            if self._tool_manager.get_tool(tool_name) is not None:
                self._tool_manager.set_tool_enabled(tool_name, enabled)

    @staticmethod
    def _parse_rate_limit(value: object) -> int | None:
        if value is None:
            return None
        if isinstance(value, bool):
            raise ValueError("rate_limit_per_minute must be an integer or null")
        try:
            result = int(value)  # type: ignore[arg-type]
        except (TypeError, ValueError) as exc:
            raise ValueError(
                "rate_limit_per_minute must be an integer or null"
            ) from exc
        if result < 0:
            raise ValueError("rate_limit_per_minute must be >= 0")
        return result
