#!/usr/bin/env python3
"""管理台图谱审核用例。"""

from __future__ import annotations

from uuid import UUID

from ports.admin_repository import JsonObject
from ports.audit import AuditPort
from ports.graph import GraphMaintenanceRepository


class GraphAdminService:
    """查询并审核待定图谱关系。"""

    def __init__(
        self,
        *,
        repository: GraphMaintenanceRepository | None,
        audit_service: AuditPort,
    ) -> None:
        self._repository = repository
        self._audit_service = audit_service

    async def pending(self, limit: int = 50) -> list[JsonObject]:
        if self._repository is None:
            return []
        return await self._repository.list_pending_relations(limit)

    async def review(
        self,
        relation_id: str,
        *,
        approve: bool,
        actor: str = "web-admin",
    ) -> JsonObject:
        if self._repository is None:
            raise RuntimeError("graph repository unavailable")
        reviewed = await self._repository.review_relation(
            UUID(relation_id),
            approve=bool(approve),
            reviewer=actor,
        )
        await self._audit_service.record_admin(
            actor=actor,
            action="graph_relation_review",
            target=relation_id,
            status="ok" if reviewed else "not_found",
            detail={"approve": bool(approve)},
        )
        return {"reviewed": reviewed, "approve": bool(approve)}
