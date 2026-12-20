#!/usr/bin/env python3
# Inari · 审计写入服务；审计失败不阻断业务
# 文件：system/units/AuditUnit/service.py
# 版本：随 Inari 仓库统一管理
# 依赖：logging, ports.memory, ports.tools, shared.observability, typing, uuid
# 联动：被 composition.runtime, units.AdminUnit.service, units.ToolUnit.manager 导入
# 层级：L2 — 业务单元
"""审计写入服务；审计失败不阻断业务。"""

from __future__ import annotations

import logging
from typing import Any
from uuid import UUID

from ports.admin_repository import AuditRepository
from ports.memory import MemoryScope
from ports.tools import ToolAuditRecord, ToolStore
from shared.observability import emit_event

logger = logging.getLogger(__name__)


# ============================================================================
# 1. 主要实现
# ============================================================================
class AuditService:
    """AuditService：审计写入服务；审计失败不阻断业务。"""
    def __init__(
        self,
        *,
        tool_store: ToolStore | None = None,
        admin_repository: AuditRepository | None = None,
    ) -> None:
        """初始化实例。"""
        self._tool_store = tool_store
        self._admin_repository = admin_repository

    async def record_tool(
        self,
        *,
        request_id: str | None,
        scope: MemoryScope,
        user_id: str,
        tool_name: str,
        arguments_hash: str,
        arguments_preview: str,
        status: str,
        approval_id: UUID | None = None,
        error_type: str | None = None,
        latency_ms: int = 0,
        result_summary: str | None = None,
    ) -> None:
        """record_tool：实现审计写入服务；审计失败不阻断业务对应逻辑。

        Args:
            request_id: 参数。（str | None）
            scope: 记忆作用域。（MemoryScope）
            user_id: QQ 用户 ID。（str）
            tool_name: 工具名称。（str）
            arguments_hash: 参数。（str）
            arguments_preview: 参数。（str）
            status: 参数。（str）
            approval_id: 参数。（UUID | None）
            error_type: 参数。（str | None）
            latency_ms: 参数。（int）
            result_summary: 参数。（str | None）

        Returns:
            None。
        """
        emit_event(
            "tool.call",
            request_id=request_id,
            tool=tool_name[:80],
            status=status,
            error_type=error_type,
            latency_ms=latency_ms,
            approval_id=str(approval_id) if approval_id else None,
        )
        if self._tool_store is None:
            return
        record = ToolAuditRecord(
            request_id=request_id,
            scope=scope,
            user_id=user_id,
            tool_name=tool_name[:80],
            arguments_hash=arguments_hash,
            arguments_preview=arguments_preview,
            status=status,
            approval_id=approval_id,
            error_type=error_type,
            latency_ms=latency_ms,
            result_summary=result_summary,
        )
        try:
            await self._tool_store.record_tool_audit(record)
        except Exception as exc:  # noqa: BLE001
            logger.warning("tool audit write failed: %s", type(exc).__name__)

    async def record_admin(
        self,
        *,
        actor: str,
        action: str,
        target: str | None,
        status: str,
        detail: dict[str, Any] | None = None,
    ) -> None:
        """record_admin：实现审计写入服务；审计失败不阻断业务对应逻辑。

        Args:
            actor: 参数。（str）
            action: 参数。（str）
            target: 参数。（str | None）
            status: 参数。（str）
            detail: 参数。（dict[str, Any] | None）

        Returns:
            None。
        """
        if self._admin_repository is None:
            return
        try:
            await self._admin_repository.record_admin_audit(
                actor=actor,
                action=action,
                target=target,
                status=status,
                detail=detail or {},
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("admin audit write failed: %s", type(exc).__name__)
