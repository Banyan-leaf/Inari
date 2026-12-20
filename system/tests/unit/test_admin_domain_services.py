#!/usr/bin/env python3
# Inari · Admin 领域服务拆分测试
# 文件：system/tests/unit/test_admin_domain_services.py
# 版本：随 Inari 仓库统一管理
# 依赖：shared settings, units.AdminUnit, unittest
# 联动：无直接导入方
# 层级：Test — 单元测试
"""Admin Memory、Graph 与 MCP 领域服务测试。"""

from __future__ import annotations

from datetime import UTC, datetime
import unittest

from shared.graph_settings import GraphSettings
from units.AdminUnit.graph_service import GraphAdminService
from units.AdminUnit.mcp_service import McpAdminService
from units.AdminUnit.memory_service import MemoryAdminService


class _Audit:
    def __init__(self) -> None:
        self.records: list[dict] = []

    async def record_admin(self, **kwargs) -> None:
        self.records.append(kwargs)


class _MemoryStore:
    def __init__(self) -> None:
        self.aliases: list[dict] = []

    async def upsert_user_alias(self, **kwargs):
        row = {
            **kwargs,
            "created_at": datetime(2026, 1, 1, tzinfo=UTC),
            "updated_at": datetime(2026, 1, 2, tzinfo=UTC),
        }
        self.aliases.append(row)
        return row

    async def deactivate_user_alias(self, **kwargs) -> bool:
        return True

    async def list_embedding_reindex_candidates(self, **kwargs):
        return []


class _GraphRepository:
    def __init__(self) -> None:
        self.reviews: list[tuple] = []

    async def list_pending_relations(self, limit: int):
        return [{"id": "pending", "limit": limit}]

    async def review_relation(self, relation_id, *, approve: bool, reviewer: str):
        self.reviews.append((relation_id, approve, reviewer))
        return True


class _McpUnit:
    def __init__(self) -> None:
        self.calls: list[tuple] = []

    async def servers(self):
        return [{"name": "context7", "status": "ok"}]

    async def save_server(self, payload, actor):
        self.calls.append(("save", payload, actor))
        return {"saved": True}

    async def delete_server(self, name, actor):
        return {"deleted": name, "actor": actor}

    async def toggle_server(self, name, enabled, actor):
        return {"name": name, "enabled": enabled, "actor": actor}

    async def refresh(self, actor):
        self.calls.append(("refresh", actor))
        return {"refreshed": True}


class AdminDomainServicesTest(unittest.IsolatedAsyncioTestCase):
    async def test_memory_alias_serialization_and_dry_run_reindex(self) -> None:
        audit = _Audit()
        service = MemoryAdminService(
            memory_store=_MemoryStore(),
            admin_repository=None,
            graph_repository=None,
            graph_enabled=False,
            graph_settings=GraphSettings(),
            embedding_provider=None,
            embedding_settings=None,
            audit_service=audit,
        )

        alias = await service.save_alias(alias="月汐", subject_user_id="42")
        dry_run = await service.reindex_embeddings(
            force=True,
            dry_run=True,
        )

        self.assertEqual(alias["created_at"], "2026-01-01T00:00:00+00:00")
        self.assertEqual(dry_run, {"scanned": 0, "updated": 0, "dry_run": True})
        self.assertEqual([item["action"] for item in audit.records], ["alias_save", "memory_reindex"])

    async def test_graph_review_is_audited(self) -> None:
        audit = _Audit()
        repository = _GraphRepository()
        service = GraphAdminService(repository=repository, audit_service=audit)

        result = await service.review(
            "12345678-1234-5678-1234-567812345678",
            approve=True,
            actor="tester",
        )

        self.assertEqual(result, {"reviewed": True, "approve": True})
        self.assertEqual(audit.records[0]["action"], "graph_relation_review")

    async def test_mcp_service_preserves_payloads(self) -> None:
        unit = _McpUnit()
        service = McpAdminService(unit)

        self.assertEqual((await service.servers())[0]["name"], "context7")
        self.assertEqual(await service.save({"name": "x"}), {"saved": True})
        self.assertEqual(await service.refresh(), {"refreshed": True})
        self.assertEqual(unit.calls[0], ("save", {"name": "x"}, "web-admin"))


if __name__ == "__main__":
    unittest.main()
