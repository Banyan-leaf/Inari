"""Contract tests for the split Admin HTTP route registrars."""

from __future__ import annotations

from typing import Any, cast
import unittest

from quart import Quart

from adapters.driving.http.admin import register_admin_routes
from ports.admin import AdminService
from shared.admin_settings import AdminSettings


class _AdminRuntime:
    def __init__(self) -> None:
        self.memory_query: dict[str, Any] | None = None

    async def admin_mcp_servers(self) -> list[dict[str, Any]]:
        return [{"name": "context7", "enabled": True}]

    async def admin_memories(self, **kwargs: Any) -> list[dict[str, Any]]:
        self.memory_query = kwargs
        return [{"id": "memory-1"}]


class AdminHttpRouteContractTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.runtime = _AdminRuntime()
        self.app = Quart(__name__)
        register_admin_routes(
            self.app,
            lambda: cast(AdminService, self.runtime),
            AdminSettings(
                enabled=True,
                api_token="test-token",
                console_dir="/missing-admin-console",
            ),
        )
        self.client = self.app.test_client()
        self.auth = {"Authorization": "Bearer test-token"}

    def test_memory_and_mcp_route_contracts_are_registered(self) -> None:
        actual = {
            rule.endpoint: (
                rule.rule,
                frozenset(rule.methods - {"HEAD", "OPTIONS"}),
            )
            for rule in self.app.url_map.iter_rules()
        }
        expected = {
            "inari-admin-api-memories": ("/admin/api/memories", frozenset({"GET"})),
            "inari-admin-api-memory-update": (
                "/admin/api/memories/update",
                frozenset({"POST"}),
            ),
            "inari-admin-api-memory-deactivate": (
                "/admin/api/memories/deactivate",
                frozenset({"POST"}),
            ),
            "inari-admin-api-memory-reindex": (
                "/admin/api/memories/reindex",
                frozenset({"POST"}),
            ),
            "inari-admin-api-aliases": ("/admin/api/aliases", frozenset({"GET"})),
            "inari-admin-api-alias-save": ("/admin/api/aliases", frozenset({"POST"})),
            "inari-admin-api-alias-delete": (
                "/admin/api/aliases/delete",
                frozenset({"POST"}),
            ),
            "inari-admin-api-mcp-servers": (
                "/admin/api/mcp/servers",
                frozenset({"GET"}),
            ),
            "inari-admin-api-mcp-save": (
                "/admin/api/mcp/servers",
                frozenset({"POST"}),
            ),
            "inari-admin-api-mcp-delete": (
                "/admin/api/mcp/servers/delete",
                frozenset({"POST"}),
            ),
            "inari-admin-api-mcp-toggle": (
                "/admin/api/mcp/servers/toggle",
                frozenset({"POST"}),
            ),
            "inari-admin-api-mcp-refresh": (
                "/admin/api/mcp/refresh",
                frozenset({"POST"}),
            ),
            "inari-admin-api-approvals": (
                "/admin/api/tool-approvals",
                frozenset({"GET"}),
            ),
            "inari-admin-api-tool-audit": (
                "/admin/api/tool-audit",
                frozenset({"GET"}),
            ),
            "inari-admin-api-tools": ("/admin/api/tools", frozenset({"GET"})),
            "inari-admin-api-tool-policies": (
                "/admin/api/tool-policies",
                frozenset({"GET"}),
            ),
            "inari-admin-api-tool-policy-save": (
                "/admin/api/tool-policies",
                frozenset({"POST"}),
            ),
            "inari-admin-api-tool-policy-delete": (
                "/admin/api/tool-policies/delete",
                frozenset({"POST"}),
            ),
            "inari-admin-api-tool-toggle": (
                "/admin/api/tools/toggle",
                frozenset({"POST"}),
            ),
            "inari-admin-api-approve": (
                "/admin/api/tool-approvals/approve",
                frozenset({"POST"}),
            ),
            "inari-admin-api-deny": (
                "/admin/api/tool-approvals/deny",
                frozenset({"POST"}),
            ),
            "inari-admin-api-graph-pending": (
                "/admin/api/graph/pending",
                frozenset({"GET"}),
            ),
            "inari-admin-api-graph-review": (
                "/admin/api/graph/review",
                frozenset({"POST"}),
            ),
            "inari-admin-api-config": ("/admin/api/config", frozenset({"GET"})),
            "inari-admin-api-config-versions": (
                "/admin/api/config-versions",
                frozenset({"GET"}),
            ),
            "inari-admin-api-config-snapshot": (
                "/admin/api/config/snapshot",
                frozenset({"POST"}),
            ),
            "inari-admin-api-config-diff": (
                "/admin/api/config/diff",
                frozenset({"GET"}),
            ),
            "inari-admin-api-config-rollback": (
                "/admin/api/config/rollback",
                frozenset({"POST"}),
            ),
            "inari-admin-api-overview": (
                "/admin/api/overview",
                frozenset({"GET"}),
            ),
            "inari-admin-api-jobs": ("/admin/api/jobs", frozenset({"GET"})),
            "inari-admin-api-usage": ("/admin/api/usage", frozenset({"GET"})),
            "inari-admin-api-evaluation": (
                "/admin/api/evaluation",
                frozenset({"GET"}),
            ),
            "inari-admin-api-admin-audit": (
                "/admin/api/admin-audit",
                frozenset({"GET"}),
            ),
        }
        self.assertEqual({key: actual[key] for key in expected}, expected)

    async def test_split_routes_preserve_auth_validation_and_success_payloads(self) -> None:
        unauthorized = await self.client.get("/admin/api/mcp/servers")
        self.assertEqual(unauthorized.status_code, 401)
        self.assertEqual(
            await unauthorized.get_json(),
            {"ok": False, "error": "unauthorized"},
        )

        mcp_response = await self.client.get(
            "/admin/api/mcp/servers",
            headers=self.auth,
        )
        self.assertEqual(mcp_response.status_code, 200)
        self.assertEqual(
            await mcp_response.get_json(),
            {"ok": True, "data": [{"name": "context7", "enabled": True}]},
        )

        memory_response = await self.client.get(
            "/admin/api/memories?scope=private&limit=2",
            headers=self.auth,
        )
        self.assertEqual(memory_response.status_code, 200)
        self.assertEqual(
            await memory_response.get_json(),
            {"ok": True, "data": [{"id": "memory-1"}]},
        )
        self.assertEqual(
            self.runtime.memory_query,
            {
                "scope": "private",
                "subject_user_id": None,
                "include_inactive": False,
                "limit": 2,
            },
        )

        invalid = await self.client.post(
            "/admin/api/mcp/servers/delete",
            headers=self.auth,
            json={},
        )
        self.assertEqual(invalid.status_code, 400)
        self.assertEqual(
            await invalid.get_json(),
            {"ok": False, "error": "name is required"},
        )

        for path, payload, message in (
            (
                "/admin/api/tools/toggle",
                {},
                "tool_name and boolean enabled are required",
            ),
            (
                "/admin/api/graph/review",
                {},
                "relation_id and boolean approve are required",
            ),
            ("/admin/api/config/diff", None, "id is required"),
            ("/admin/api/config/rollback", {}, "snapshot_id is required"),
        ):
            if payload is None:
                response = await self.client.get(path, headers=self.auth)
            else:
                response = await self.client.post(path, headers=self.auth, json=payload)
            self.assertEqual(response.status_code, 400)
            self.assertEqual(
                await response.get_json(),
                {"ok": False, "error": message},
            )


if __name__ == "__main__":
    unittest.main()
