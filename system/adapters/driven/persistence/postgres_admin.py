#!/usr/bin/env python3
# Inari · M4 管理台只读查询、审计与工具开关持久化
# 文件：system/adapters/driven/persistence/postgres_admin.py
# 版本：随 Inari 仓库统一管理
# 依赖：asyncpg, datetime, json, os, typing, uuid
# 联动：被 composition.runtime, tests.integration.test_admin_repo 导入
# 层级：Adapter — Driven / persistence
"""M4 管理台只读查询、审计与工具开关持久化。"""

from __future__ import annotations

from typing import Any

import asyncpg

from adapters.driven.persistence.postgres_admin_memory import (
    PostgresAdminMemoryRepository,
)
from adapters.driven.persistence.postgres_admin_observability import (
    PostgresAdminObservabilityRepository,
)
from adapters.driven.persistence.postgres_admin_config import (
    PostgresAdminConfigRepository,
)
from adapters.driven.persistence.postgres_mcp_registry import (
    PostgresMcpRegistryRepository,
)


class PostgresAdminRepository:
    """PostgresAdminRepository：M4 管理台只读查询、审计与工具开关持久化。"""
    def __init__(self, pool: asyncpg.Pool) -> None:
        """初始化实例。"""
        self._memory = PostgresAdminMemoryRepository(pool)
        self._config = PostgresAdminConfigRepository(pool)
        self._observability = PostgresAdminObservabilityRepository(pool)
        self._mcp_registry = PostgresMcpRegistryRepository(pool)

    async def overview(self) -> dict[str, Any]:
        """overview：实现M4 管理台只读查询、审计与工具开关持久化对应逻辑。

        Returns:
            dict[str, Any]。
        """
        return await self._observability.overview()

    async def list_memories(
        self,
        *,
        scope_type: str | None = None,
        scope_id: str | None = None,
        subject_user_id: str | None = None,
        include_inactive: bool = False,
        limit: int = 100,
    ) -> list[dict[str, Any]]:
        """list_memories：实现M4 管理台只读查询、审计与工具开关持久化对应逻辑。

        Args:
            scope_type: 参数。（str | None）
            scope_id: 参数。（str | None）
            subject_user_id: 参数。（str | None）
            include_inactive: 参数。（bool）
            limit: 参数。（int）

        Returns:
            list[dict[str, Any]]。
        """
        return await self._memory.list_memories(
            scope_type=scope_type,
            scope_id=scope_id,
            subject_user_id=subject_user_id,
            include_inactive=include_inactive,
            limit=limit,
        )

    async def list_jobs(self, limit: int = 50) -> dict[str, Any]:
        """list_jobs：实现M4 管理台只读查询、审计与工具开关持久化对应逻辑。

        Args:
            limit: 参数。（int）

        Returns:
            dict[str, Any]。
        """
        return await self._observability.list_jobs(limit)

    async def list_approvals(
        self, status: str | None = None, limit: int = 100
    ) -> list[dict[str, Any]]:
        """list_approvals：实现M4 管理台只读查询、审计与工具开关持久化对应逻辑。

        Args:
            status: 参数。（str | None）
            limit: 参数。（int）

        Returns:
            list[dict[str, Any]]。
        """
        return await self._observability.list_approvals(status, limit)

    async def recent_tool_audit(self, limit: int = 100) -> list[dict[str, Any]]:
        """recent_tool_audit：实现M4 管理台只读查询、审计与工具开关持久化对应逻辑。

        Args:
            limit: 参数。（int）

        Returns:
            list[dict[str, Any]]。
        """
        return await self._observability.recent_tool_audit(limit)

    async def usage_summary(self, days: int = 7) -> dict[str, Any]:
        """usage_summary：实现M4 管理台只读查询、审计与工具开关持久化对应逻辑。

        Args:
            days: 参数。（int）

        Returns:
            dict[str, Any]。
        """
        return await self._observability.usage_summary(days)

    async def recent_admin_audit(self, limit: int = 100) -> list[dict[str, Any]]:
        """recent_admin_audit：实现M4 管理台只读查询、审计与工具开关持久化对应逻辑。

        Args:
            limit: 参数。（int）

        Returns:
            list[dict[str, Any]]。
        """
        return await self._observability.recent_admin_audit(limit)

    async def list_mcp_server_rows(self) -> list[dict[str, Any]]:
        """list_mcp_server_rows：实现M4 管理台只读查询、审计与工具开关持久化对应逻辑。

        Returns:
            list[dict[str, Any]]。
        """
        return await self._mcp_registry.list_mcp_server_rows()

    async def upsert_mcp_server(
        self,
        *,
        name: str,
        config: dict[str, Any],
        enabled: bool,
        actor: str,
    ) -> None:
        """upsert_mcp_server：实现M4 管理台只读查询、审计与工具开关持久化对应逻辑。

        Args:
            name: 名称。（str）
            config: 参数。（dict[str, Any]）
            enabled: 参数。（bool）
            actor: 参数。（str）

        Returns:
            None。
        """
        await self._mcp_registry.upsert_mcp_server(
            name=name, config=config, enabled=enabled, actor=actor
        )

    async def replace_mcp_servers(
        self, servers: list[dict[str, Any]], actor: str
    ) -> None:
        """replace_mcp_servers：实现M4 管理台只读查询、审计与工具开关持久化对应逻辑。

        Args:
            servers: 参数。（list[dict[str, Any]]）
            actor: 参数。（str）

        Returns:
            None。
        """
        await self._mcp_registry.replace_mcp_servers(servers, actor)

    async def delete_mcp_server(self, name: str) -> bool:
        """delete_mcp_server：实现M4 管理台只读查询、审计与工具开关持久化对应逻辑。

        Args:
            name: 名称。（str）

        Returns:
            bool。
        """
        return await self._mcp_registry.delete_mcp_server(name)

    async def set_mcp_server_enabled(
        self, name: str, enabled: bool, actor: str
    ) -> bool:
        """set_mcp_server_enabled：实现M4 管理台只读查询、审计与工具开关持久化对应逻辑。

        Args:
            name: 名称。（str）
            enabled: 参数。（bool）
            actor: 参数。（str）

        Returns:
            bool。
        """
        return await self._mcp_registry.set_mcp_server_enabled(
            name, enabled, actor
        )

    async def record_mcp_server_status(
        self,
        *,
        name: str,
        status: str,
        error: str | None,
        tool_count: int,
    ) -> None:
        """record_mcp_server_status：实现M4 管理台只读查询、审计与工具开关持久化对应逻辑。

        Args:
            name: 名称。（str）
            status: 参数。（str）
            error: 参数。（str | None）
            tool_count: 参数。（int）

        Returns:
            None。
        """
        await self._mcp_registry.record_mcp_server_status(
            name=name,
            status=status,
            error=error,
            tool_count=tool_count,
        )

    async def list_mcp_server_statuses(self) -> dict[str, dict[str, Any]]:
        """list_mcp_server_statuses：实现M4 管理台只读查询、审计与工具开关持久化对应逻辑。

        Returns:
            dict[str, dict[str, Any]]。
        """
        return await self._mcp_registry.list_mcp_server_statuses()

    async def replace_mcp_tools(
        self, server_name: str, tools: list[dict[str, Any]]
    ) -> None:
        """replace_mcp_tools：实现M4 管理台只读查询、审计与工具开关持久化对应逻辑。

        Args:
            server_name: 参数。（str）
            tools: 工具列表。（list[dict[str, Any]]）

        Returns:
            None。
        """
        await self._mcp_registry.replace_mcp_tools(server_name, tools)

    async def list_mcp_tools(
        self, server_name: str | None = None
    ) -> list[dict[str, Any]]:
        """list_mcp_tools：实现M4 管理台只读查询、审计与工具开关持久化对应逻辑。

        Args:
            server_name: 参数。（str | None）

        Returns:
            list[dict[str, Any]]。
        """
        return await self._mcp_registry.list_mcp_tools(server_name)

    async def list_tool_policies(self) -> list[dict[str, Any]]:
        """list_tool_policies：实现M4 管理台只读查询、审计与工具开关持久化对应逻辑。

        Returns:
            list[dict[str, Any]]。
        """
        return await self._config.list_tool_policies()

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
    ) -> None:
        """upsert_tool_policy：实现M4 管理台只读查询、审计与工具开关持久化对应逻辑。

        Args:
            scope_type: 参数。（str）
            scope_id: 参数。（str）
            tool_name: 工具名称。（str）
            decision: 参数。（str）
            require_approval: 参数。（bool | None）
            rate_limit_per_minute: 参数。（int | None）
            actor: 参数。（str）

        Returns:
            None。
        """
        await self._config.upsert_tool_policy(
            scope_type=scope_type,
            scope_id=scope_id,
            tool_name=tool_name,
            decision=decision,
            require_approval=require_approval,
            rate_limit_per_minute=rate_limit_per_minute,
            actor=actor,
        )

    async def delete_tool_policy(
        self, scope_type: str, scope_id: str, tool_name: str
    ) -> bool:
        """delete_tool_policy：实现M4 管理台只读查询、审计与工具开关持久化对应逻辑。

        Args:
            scope_type: 参数。（str）
            scope_id: 参数。（str）
            tool_name: 工具名称。（str）

        Returns:
            bool。
        """
        return await self._config.delete_tool_policy(
            scope_type, scope_id, tool_name
        )

    async def get_config_snapshot(self, snapshot_id: int) -> dict[str, Any] | None:
        """get_config_snapshot：实现M4 管理台只读查询、审计与工具开关持久化对应逻辑。

        Args:
            snapshot_id: 参数。（int）

        Returns:
            dict[str, Any] | None。
        """
        return await self._config.get_config_snapshot(snapshot_id)

    async def replace_tool_toggles(
        self, toggles: dict[str, bool], actor: str
    ) -> None:
        """replace_tool_toggles：实现M4 管理台只读查询、审计与工具开关持久化对应逻辑。

        Args:
            toggles: 参数。（dict[str, bool]）
            actor: 参数。（str）

        Returns:
            None。
        """
        await self._config.replace_tool_toggles(toggles, actor)

    async def replace_tool_policies(
        self, policies: list[dict[str, Any]], actor: str
    ) -> None:
        """replace_tool_policies：实现M4 管理台只读查询、审计与工具开关持久化对应逻辑。

        Args:
            policies: 参数。（list[dict[str, Any]]）
            actor: 参数。（str）

        Returns:
            None。
        """
        await self._config.replace_tool_policies(policies, actor)

    async def insert_config_snapshot(
        self, *, version_hash: str, payload: dict[str, Any], actor: str
    ) -> dict[str, Any]:
        """insert_config_snapshot：实现M4 管理台只读查询、审计与工具开关持久化对应逻辑。

        Args:
            version_hash: 参数。（str）
            payload: 参数。（dict[str, Any]）
            actor: 参数。（str）

        Returns:
            dict[str, Any]。
        """
        return await self._config.insert_config_snapshot(
            version_hash=version_hash, payload=payload, actor=actor
        )

    async def list_config_snapshots(self, limit: int = 20) -> list[dict[str, Any]]:
        """list_config_snapshots：实现M4 管理台只读查询、审计与工具开关持久化对应逻辑。

        Args:
            limit: 参数。（int）

        Returns:
            list[dict[str, Any]]。
        """
        return await self._config.list_config_snapshots(limit)

    async def record_admin_audit(
        self,
        *,
        actor: str,
        action: str,
        target: str | None,
        status: str,
        detail: dict[str, Any] | None = None,
    ) -> None:
        """record_admin_audit：实现M4 管理台只读查询、审计与工具开关持久化对应逻辑。

        Args:
            actor: 参数。（str）
            action: 参数。（str）
            target: 参数。（str | None）
            status: 参数。（str）
            detail: 参数。（dict[str, Any] | None）

        Returns:
            None。
        """
        await self._config.record_admin_audit(
            actor=actor,
            action=action,
            target=target,
            status=status,
            detail=detail,
        )

    async def load_tool_toggles(self) -> dict[str, bool]:
        """load_tool_toggles：实现M4 管理台只读查询、审计与工具开关持久化对应逻辑。

        Returns:
            dict[str, bool]。
        """
        return await self._config.load_tool_toggles()

    async def set_tool_toggle(
        self, tool_name: str, enabled: bool, actor: str
    ) -> None:
        """set_tool_toggle：实现M4 管理台只读查询、审计与工具开关持久化对应逻辑。

        Args:
            tool_name: 工具名称。（str）
            enabled: 参数。（bool）
            actor: 参数。（str）

        Returns:
            None。
        """
        await self._config.set_tool_toggle(tool_name, enabled, actor)
