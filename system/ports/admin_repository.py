#!/usr/bin/env python3
"""管理台持久化能力端口。

这些协议按使用方拆分，避免业务单元依赖具体 PostgreSQL repository。
JSON 载荷本身允许异构值；这里的 ``Any`` 不用于隐藏跨层依赖。
"""

from __future__ import annotations

from typing import Any, Protocol

JsonObject = dict[str, Any]


class AuditRepository(Protocol):
    """管理操作审计写入端口。"""

    async def record_admin_audit(
        self,
        *,
        actor: str,
        action: str,
        target: str | None,
        status: str,
        detail: JsonObject | None = None,
    ) -> None: ...


class McpRegistryRepository(AuditRepository, Protocol):
    """MCP server 配置、状态和工具 schema 缓存端口。"""

    async def list_mcp_server_rows(self) -> list[JsonObject]: ...

    async def upsert_mcp_server(
        self, *, name: str, config: JsonObject, enabled: bool, actor: str
    ) -> None: ...

    async def delete_mcp_server(self, name: str) -> bool: ...

    async def set_mcp_server_enabled(
        self, name: str, enabled: bool, actor: str
    ) -> bool: ...

    async def record_mcp_server_status(
        self, *, name: str, status: str, error: str | None, tool_count: int
    ) -> None: ...

    async def list_mcp_server_statuses(self) -> dict[str, JsonObject]: ...

    async def replace_mcp_tools(
        self, server_name: str, tools: list[JsonObject]
    ) -> None: ...

    async def list_mcp_tools(
        self, server_name: str | None = None
    ) -> list[JsonObject]: ...


class AdminObservabilityRepository(Protocol):
    """Dashboard, jobs, usage and audit read model."""

    async def overview(self) -> JsonObject: ...

    async def list_jobs(self, limit: int = 50) -> JsonObject: ...

    async def list_approvals(
        self, status: str | None = None, limit: int = 100
    ) -> list[JsonObject]: ...

    async def recent_tool_audit(self, limit: int = 100) -> list[JsonObject]: ...

    async def usage_summary(self, days: int = 7) -> JsonObject: ...

    async def recent_admin_audit(self, limit: int = 100) -> list[JsonObject]: ...


class AdminMemoryQueryRepository(Protocol):
    """Admin memory-list read model."""

    async def list_memories(
        self,
        *,
        scope_type: str | None = None,
        scope_id: str | None = None,
        subject_user_id: str | None = None,
        include_inactive: bool = False,
        limit: int = 100,
    ) -> list[JsonObject]: ...


class AdminRepositoryPort(
    McpRegistryRepository,
    AdminObservabilityRepository,
    AdminMemoryQueryRepository,
    Protocol,
):
    """管理台用例所需的聚合 repository 端口。

    后续 AdminUnit 按领域拆分时，这个兼容聚合端口也可随之拆小。
    """

    async def list_tool_policies(self) -> list[JsonObject]: ...

    async def upsert_tool_policy(
        self,
        *,
        scope_type: str,
        scope_id: str,
        tool_name: str,
        decision: str,
        require_approval: bool | None,
        rate_limit_per_minute: int | None,
        actor: str,
    ) -> None: ...

    async def delete_tool_policy(
        self, scope_type: str, scope_id: str, tool_name: str
    ) -> bool: ...

    async def load_tool_toggles(self) -> dict[str, bool]: ...

    async def set_tool_toggle(
        self, tool_name: str, enabled: bool, actor: str
    ) -> None: ...

    async def replace_tool_toggles(
        self, toggles: dict[str, bool], actor: str
    ) -> None: ...

    async def replace_tool_policies(
        self, policies: list[JsonObject], actor: str
    ) -> None: ...

    async def replace_mcp_servers(
        self, servers: list[JsonObject], actor: str
    ) -> None: ...

    async def get_config_snapshot(self, snapshot_id: int) -> JsonObject | None: ...

    async def insert_config_snapshot(
        self, *, version_hash: str, payload: JsonObject, actor: str
    ) -> JsonObject: ...

    async def list_config_snapshots(self, limit: int = 20) -> list[JsonObject]: ...
