#!/usr/bin/env python3
# Inari · M3 工具端口：注册、执行、审批与审计抽象
# 文件：system/ports/db/tools.py
# 版本：随 Inari 仓库统一管理
# 依赖：dataclasses, datetime, ports.chat, ports.llm, ports.memory, typing, uuid
# 联动：被 ports.tools, tests.unit.test_chat_module 导入
# 层级：L0 — Ports
"""M3 工具端口：注册、执行、审批与审计抽象。"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any, Literal, Protocol
from uuid import UUID

from ports.chat import ChatRequest
from ports.llm import LlmToolSpec
from ports.memory import MemoryScope

ToolRisk = Literal["read", "write", "dangerous"]


# ============================================================================
# 1. 主要实现
# ============================================================================
@dataclass(frozen=True, slots=True)
class ToolExample:
    """ToolExample：M3 工具端口：注册、执行、审批与审计抽象。"""
    request: str
    arguments: dict[str, Any] = field(default_factory=dict[str, Any])


@dataclass(frozen=True, slots=True)
class ToolManifest:
    """ToolManifest：M3 工具端口：注册、执行、审批与审计抽象。"""
    name: str
    description: str
    parameters: dict[str, Any]
    risk: ToolRisk = "read"
    admin_only: bool = False
    allowed_scopes: tuple[str, ...] = ("group", "private")
    requires_approval: bool = False
    timeout_seconds: float = 20.0
    enabled: bool = True
    category: str = "general"
    tags: tuple[str, ...] = ()
    when_to_use: str = ""
    when_not_to_use: str = ""
    returns: str = ""
    examples: tuple[ToolExample, ...] = ()


@dataclass(frozen=True, slots=True)
class ToolContext:
    """ToolContext：M3 工具端口：注册、执行、审批与审计抽象。"""
    scope: MemoryScope
    user_id: str
    request_id: str
    is_admin: bool = False
    request_text: str | None = None


@dataclass(frozen=True, slots=True)
class ToolResult:
    """ToolResult：M3 工具端口：注册、执行、审批与审计抽象。"""
    ok: bool
    content: str
    error_type: str | None = None
    approval_id: UUID | None = None


@dataclass(frozen=True, slots=True)
class ToolApproval:
    """ToolApproval：M3 工具端口：注册、执行、审批与审计抽象。"""
    id: UUID
    request_id: str | None
    scope: MemoryScope
    user_id: str
    tool_name: str
    arguments_hash: str
    arguments_preview: str
    status: str
    decided_by_user_id: str | None
    decided_at: datetime | None
    expires_at: datetime
    created_at: datetime
    request_text: str | None = None
    request_is_admin: bool = False
    confirmation_code: str | None = None


@dataclass(frozen=True, slots=True)
class ToolAuditRecord:
    """ToolAuditRecord：M3 工具端口：注册、执行、审批与审计抽象。"""
    request_id: str | None
    scope: MemoryScope
    user_id: str
    tool_name: str
    arguments_hash: str
    arguments_preview: str
    status: str
    approval_id: UUID | None = None
    error_type: str | None = None
    latency_ms: int = 0
    result_summary: str | None = None


class Tool(Protocol):
    """Tool：M3 工具端口：注册、执行、审批与审计抽象的端口/协议接口。"""
    manifest: ToolManifest

    async def execute(
        self, arguments: dict[str, Any], context: ToolContext
    ) -> ToolResult: ...


class ToolStore(Protocol):
    """ToolStore：M3 工具端口：注册、执行、审批与审计抽象的端口/协议接口。"""
    async def find_approved(
        self,
        *,
        scope: MemoryScope,
        user_id: str,
        tool_name: str,
        arguments_hash: str,
    ) -> ToolApproval | None: ...

    async def create_pending(
        self,
        *,
        request_id: str | None,
        scope: MemoryScope,
        user_id: str,
        tool_name: str,
        arguments_hash: str,
        arguments_preview: str,
        timeout_seconds: int,
        request_text: str | None = None,
        request_is_admin: bool = False,
        confirmation_code: str | None = None,
    ) -> ToolApproval: ...

    async def consume_approval(self, approval_id: UUID) -> bool: ...

    async def decide_approval(
        self, approval_id: UUID, status: str, admin_user_id: str
    ) -> bool: ...

    async def list_pending(
        self, scope: MemoryScope | None = None, limit: int = 20
    ) -> list[ToolApproval]: ...

    async def expire_overdue(self, scope: MemoryScope | None = None) -> int: ...

    async def get_approval(self, approval_id: UUID) -> ToolApproval | None: ...

    async def record_tool_audit(self, record: ToolAuditRecord) -> None: ...


@dataclass(frozen=True, slots=True)
class ToolApprovalDecision:
    """ToolApprovalDecision：M3 工具端口：注册、执行、审批与审计抽象。"""
    reply: str
    resume_request: ChatRequest | None = None


class ToolManager(Protocol):
    """ToolManager：M3 工具端口：注册、执行、审批与审计抽象的端口/协议接口。"""
    def tool_catalog(
        self, *, scope: MemoryScope, is_admin: bool, user_id: str | None = None
    ) -> str: ...

    def list_tool_specs(
        self,
        *,
        scope: MemoryScope,
        is_admin: bool,
        user_id: str | None = None,
        query: str | None = None,
    ) -> list[LlmToolSpec]: ...

    async def execute_tool_call(
        self, name: str, raw_arguments: object, context: ToolContext
    ) -> ToolResult: ...

    async def reject_tool_call(
        self,
        name: str,
        raw_arguments: object,
        context: ToolContext,
        reason: str,
        error_type: str = "ToolLimitExceeded",
    ) -> ToolResult: ...

    def format_tool_result(self, tool_name: str, result: ToolResult) -> str: ...


class ToolRegistryAdminPort(Protocol):
    """MCP 生命周期和管理台所需的工具注册表能力。"""

    def register(self, tool: Tool) -> None: ...

    def get_tool(self, name: str) -> Tool | None: ...

    def remove_tools_by_source(self, source: str) -> list[str]: ...

    def mcp_unhealthy_servers(self) -> set[str]: ...

    def reset_mcp_circuits(self) -> None: ...

    def set_tool_enabled(self, name: str, enabled: bool) -> None: ...

    def set_tool_policies(self, policies: list[dict[str, Any]]) -> None: ...

    def reset_tool_overrides(self) -> None: ...

    def tool_inventory(self) -> list[dict[str, Any]]: ...


class ToolGatewayPort(Protocol):
    """两层工具网关依赖的最小协调器能力。"""

    async def select_small_tools(
        self,
        *,
        groups: object,
        query: str,
        context: ToolContext,
        limit: int = 12,
    ) -> str: ...

    async def call_small_tool(
        self,
        *,
        tool_name: str,
        arguments: dict[str, Any],
        context: ToolContext,
    ) -> ToolResult: ...


class ToolApprovalAdmin(Protocol):
    """ToolApprovalAdmin：M3 工具端口：注册、执行、审批与审计抽象的端口/协议接口。"""
    async def approve_tool(
        self,
        approval_id: str,
        admin_user_id: str,
        confirmation_code: str | None = None,
    ) -> str: ...

    async def approve_tool_with_resume(
        self,
        approval_id: str,
        admin_user_id: str,
        confirmation_code: str | None = None,
    ) -> ToolApprovalDecision: ...

    async def deny_tool(self, approval_id: str, admin_user_id: str) -> str: ...

    async def list_approvals(self, scope: str) -> str: ...

    async def list_all_approvals(self) -> str: ...
