"""Golden HTTP contract snapshot for the in-process Inari API."""

from __future__ import annotations

import asyncio
import copy
import json
import os
from pathlib import Path
import sys
import unittest
from typing import Any, cast

from quart import Quart, Response

from adapters.driving.http.admin import register_admin_routes
from adapters.driving.http.health import register_health_route
from ports.admin import AdminService
from shared.admin_settings import AdminSettings

SNAPSHOT_PATH = Path(__file__).resolve().parents[1] / "contracts" / "admin_http_v1.json"
TEST_TOKEN = "contract-test-token"
AUTH = {"Authorization": f"Bearer {TEST_TOKEN}"}

FIXTURES: dict[str, Any] = {
    "admin_overview": {
        "tables": {"messages": 12},
        "queues": {"tool_approvals": {"pending": 1}},
        "runtime": {
            "chat_model": "deepseek-chat",
            "embedding": "bge/1024d",
            "graph_enabled": True,
        },
    },
    "admin_memories": [
        {
            "id": "00000000-0000-0000-0000-000000000001",
            "scope_type": "private",
            "scope_id": "123",
            "subject_user_id": "123",
            "kind": "fact",
            "content": "用户喜欢美式咖啡",
            "importance": 0.8,
            "confidence": 0.9,
            "is_active": True,
            "created_at": "2026-12-20T12:00:00+00:00",
            "updated_at": "2026-12-20T12:00:00+00:00",
            "superseded_by": None,
        }
    ],
    "admin_update_memory": {
        "updated": True,
        "embedding_updated": True,
        "graph_requeued": True,
    },
    "admin_deactivate_memory": {"deactivated": True},
    "admin_reindex_embeddings": {"scanned": 4, "updated": 0, "dry_run": True},
    "admin_user_aliases": [
        {
            "id": 1,
            "alias": "咖啡搭子",
            "normalized_alias": "咖啡搭子",
            "subject_user_id": "123",
            "source": "manual",
            "confidence": 0.9,
            "is_active": True,
            "created_at": "2026-12-20T12:00:00+00:00",
            "updated_at": "2026-12-20T12:00:00+00:00",
        }
    ],
    "admin_save_alias": {
        "id": 1,
        "alias": "咖啡搭子",
        "normalized_alias": "咖啡搭子",
        "subject_user_id": "123",
        "source": "manual",
        "confidence": 0.9,
        "is_active": True,
    },
    "admin_delete_alias": {"deleted": True},
    "admin_mcp_servers": [
        {
            "name": "context7",
            "source": "env",
            "transport": "http",
            "enabled": True,
            "status": "ready",
            "tool_count": 9,
        }
    ],
    "admin_save_mcp_server": {
        "name": "demo",
        "source": "db",
        "transport": "http",
        "enabled": True,
        "status": "ready",
        "tool_count": 2,
    },
    "admin_delete_mcp_server": {"name": "demo", "deleted": True},
    "admin_toggle_mcp_server": {
        "name": "demo",
        "source": "db",
        "transport": "http",
        "enabled": False,
        "status": "disabled",
        "tool_count": 0,
    },
    "admin_refresh_mcp": {
        "servers": [{"name": "context7", "status": "ready"}],
        "tools": [{"name": "echo_text", "enabled": True}],
    },
    "admin_tool_approvals": [
        {
            "id": "approval-1",
            "scope_type": "group",
            "scope_id": "100",
            "tool_name": "demo_write",
            "status": "pending",
        }
    ],
    "admin_tool_audit": [
        {"id": 1, "tool_name": "echo_text", "status": "ok", "latency_ms": 4}
    ],
    "admin_tools": {
        "tools": [{"name": "echo_text", "risk": "read", "enabled": True}],
        "mcp_servers": [],
        "policies": [],
    },
    "admin_tool_policies": [
        {
            "scope_type": "group",
            "scope_id": "100",
            "tool_name": "echo_text",
            "decision": "allow",
            "require_approval": False,
            "rate_limit_per_minute": 20,
        }
    ],
    "admin_set_tool_policy": {
        "scope_type": "group",
        "scope_id": "100",
        "tool_name": "echo_text",
        "decision": "allow",
        "require_approval": False,
        "rate_limit_per_minute": 20,
    },
    "admin_delete_tool_policy": {"deleted": True},
    "admin_set_tool_enabled": {
        "tool": {"name": "echo_text", "risk": "read", "enabled": False}
    },
    "admin_approve_tool": {
        "reply": "已批准工具调用",
        "resumed": True,
        "delivered": True,
    },
    "admin_deny_tool": {"reply": "已拒绝工具调用"},
    "admin_graph_pending": [
        {
            "id": "relation-1",
            "subject": "用户123",
            "predicate": "喜欢",
            "object": "美式咖啡",
            "confidence": 0.54,
        }
    ],
    "admin_graph_review": {"reviewed": True, "approve": True},
    "admin_config": {
        "config": {
            "chat_model": "deepseek-chat",
            "utility_model": "deepseek-chat",
            "embedding": "bge/1024d",
            "graph_enabled": True,
            "tool_settings": {"enabled": True, "max_tool_rounds": 3},
            "mcp": [],
            "tool_toggles": {"echo_text": True},
            "tool_policies": [],
            "prompt_hashes": {"chat_system": "0123456789abcdef"},
        }
    },
    "admin_config_versions": [
        {
            "id": 7,
            "version_hash": "snapshot-hash",
            "created_at": "2026-12-20T12:00:00+00:00",
            "actor": "web-admin",
        }
    ],
    "admin_create_config_snapshot": {
        "id": 8,
        "version_hash": "new-snapshot-hash",
        "created_at": "2026-12-20T12:05:00+00:00",
        "actor": "web-admin",
    },
    "admin_config_diff": {
        "snapshot_id": 7,
        "version_hash": "snapshot-hash",
        "changed": ["tool_toggles"],
        "snapshot": {"tool_toggles": {"echo_text": True}},
        "current": {"tool_toggles": {"echo_text": False}},
    },
    "admin_rollback_config_snapshot": {
        "snapshot_id": 7,
        "version_hash": "snapshot-hash",
        "restored": ["tool_toggles", "tool_policies", "mcp_db_servers"],
    },
    "admin_jobs": {
        "turn_jobs": [{"id": 1, "status": "done", "attempts": 0}],
        "graph_extract_jobs": [],
        "graph_outbox": [],
    },
    "admin_usage": {
        "window_days": 3,
        "rows": [
            {"day": "2026-12-20", "stage": "chat", "calls": 3, "total_tokens": 128}
        ],
    },
    "admin_evaluation": {
        "available": False,
        "path": "/shared/memory_eval.json",
        "report": None,
        "acceptance_path": "/shared/m4_acceptance_report.json",
        "acceptance": None,
    },
    "admin_admin_audit": [
        {
            "id": 1,
            "actor": "web-admin",
            "action": "memory_update",
            "target": "private:123",
            "status": "ok",
        }
    ],
}


SUCCESS_SPECS: list[dict[str, Any]] = [
    {"name": "overview.success", "method": "GET", "path": "/admin/api/overview"},
    {
        "name": "memories.list",
        "method": "GET",
        "path": "/admin/api/memories?scope=private%3A123&include_inactive=true&limit=2",
    },
    {
        "name": "memories.update",
        "method": "POST",
        "path": "/admin/api/memories/update",
        "json": {
            "scope": "private:123",
            "memory_id": "00000000-0000-0000-0000-000000000001",
            "content": "用户喜欢乌龙茶",
        },
    },
    {
        "name": "memories.deactivate",
        "method": "POST",
        "path": "/admin/api/memories/deactivate",
        "json": {
            "scope": "private:123",
            "memory_id": "00000000-0000-0000-0000-000000000001",
        },
    },
    {
        "name": "memories.reindex.dry_run",
        "method": "POST",
        "path": "/admin/api/memories/reindex",
        "json": {"scope": "private:123", "force": True, "dry_run": True, "limit": 10},
    },
    {
        "name": "aliases.list",
        "method": "GET",
        "path": "/admin/api/aliases?subject_user_id=123&q=coffee&limit=2",
    },
    {
        "name": "aliases.save",
        "method": "POST",
        "path": "/admin/api/aliases",
        "json": {"alias": "咖啡搭子", "subject_user_id": "123"},
    },
    {
        "name": "aliases.delete",
        "method": "POST",
        "path": "/admin/api/aliases/delete",
        "json": {"alias": "咖啡搭子", "subject_user_id": "123"},
    },
    {
        "name": "mcp.servers",
        "method": "GET",
        "path": "/admin/api/mcp/servers",
    },
    {
        "name": "mcp.save",
        "method": "POST",
        "path": "/admin/api/mcp/servers",
        "json": {
            "name": "demo",
            "transport": "http",
            "url": "https://mcp.example.test",
            "enabled": True,
        },
    },
    {
        "name": "mcp.delete",
        "method": "POST",
        "path": "/admin/api/mcp/servers/delete",
        "json": {"name": "demo"},
    },
    {
        "name": "mcp.toggle",
        "method": "POST",
        "path": "/admin/api/mcp/servers/toggle",
        "json": {"name": "demo", "enabled": False},
    },
    {
        "name": "mcp.refresh",
        "method": "POST",
        "path": "/admin/api/mcp/refresh",
    },
    {
        "name": "approvals.list",
        "method": "GET",
        "path": "/admin/api/tool-approvals?status=pending&limit=2",
    },
    {
        "name": "tool_audit.list",
        "method": "GET",
        "path": "/admin/api/tool-audit?limit=3",
    },
    {"name": "tools.list", "method": "GET", "path": "/admin/api/tools"},
    {
        "name": "tool_policies.list",
        "method": "GET",
        "path": "/admin/api/tool-policies",
    },
    {
        "name": "tool_policies.save",
        "method": "POST",
        "path": "/admin/api/tool-policies",
        "json": {
            "scope_type": "group",
            "scope_id": "100",
            "tool_name": "echo_text",
            "decision": "allow",
            "require_approval": False,
            "rate_limit_per_minute": 20,
        },
    },
    {
        "name": "tool_policies.delete",
        "method": "POST",
        "path": "/admin/api/tool-policies/delete",
        "json": {"scope_type": "group", "scope_id": "100", "tool_name": "echo_text"},
    },
    {
        "name": "tools.toggle",
        "method": "POST",
        "path": "/admin/api/tools/toggle",
        "json": {"tool_name": "echo_text", "enabled": False},
    },
    {
        "name": "approvals.approve",
        "method": "POST",
        "path": "/admin/api/tool-approvals/approve",
        "json": {"approval_id": "approval-1", "confirmation_code": "123456"},
    },
    {
        "name": "approvals.deny",
        "method": "POST",
        "path": "/admin/api/tool-approvals/deny",
        "json": {"approval_id": "approval-1"},
    },
    {
        "name": "graph.pending",
        "method": "GET",
        "path": "/admin/api/graph/pending?limit=2",
    },
    {
        "name": "graph.review",
        "method": "POST",
        "path": "/admin/api/graph/review",
        "json": {"relation_id": "relation-1", "approve": True},
    },
    {"name": "config.read", "method": "GET", "path": "/admin/api/config"},
    {
        "name": "config.versions",
        "method": "GET",
        "path": "/admin/api/config-versions?limit=2",
    },
    {
        "name": "config.snapshot",
        "method": "POST",
        "path": "/admin/api/config/snapshot",
    },
    {
        "name": "config.diff",
        "method": "GET",
        "path": "/admin/api/config/diff?id=7",
    },
    {
        "name": "config.rollback",
        "method": "POST",
        "path": "/admin/api/config/rollback",
        "json": {"snapshot_id": 7},
    },
    {"name": "jobs.list", "method": "GET", "path": "/admin/api/jobs?limit=2"},
    {"name": "usage.read", "method": "GET", "path": "/admin/api/usage?days=3"},
    {"name": "evaluation.read", "method": "GET", "path": "/admin/api/evaluation"},
    {
        "name": "admin_audit.list",
        "method": "GET",
        "path": "/admin/api/admin-audit?limit=2",
    },
]


ERROR_SPECS: list[dict[str, Any]] = [
    {
        "name": "auth.missing_token",
        "method": "GET",
        "path": "/admin/api/overview",
        "authenticated": False,
    },
    {
        "name": "body.not_json_object",
        "method": "POST",
        "path": "/admin/api/memories/update",
        "raw_body": "[]",
        "content_type": "application/json",
    },
    {
        "name": "query.invalid_limit",
        "method": "GET",
        "path": "/admin/api/memories?limit=abc",
    },
    {
        "name": "memories.update.missing_fields",
        "method": "POST",
        "path": "/admin/api/memories/update",
        "json": {},
    },
    {
        "name": "memories.deactivate.missing_fields",
        "method": "POST",
        "path": "/admin/api/memories/deactivate",
        "json": {},
    },
    {
        "name": "aliases.save.missing_fields",
        "method": "POST",
        "path": "/admin/api/aliases",
        "json": {},
    },
    {
        "name": "aliases.delete.missing_fields",
        "method": "POST",
        "path": "/admin/api/aliases/delete",
        "json": {},
    },
    {
        "name": "mcp.delete.missing_name",
        "method": "POST",
        "path": "/admin/api/mcp/servers/delete",
        "json": {},
    },
    {
        "name": "mcp.toggle.invalid_enabled",
        "method": "POST",
        "path": "/admin/api/mcp/servers/toggle",
        "json": {"name": "demo", "enabled": "yes"},
    },
    {
        "name": "tool_policies.delete.missing_fields",
        "method": "POST",
        "path": "/admin/api/tool-policies/delete",
        "json": {},
    },
    {
        "name": "tools.toggle.missing_fields",
        "method": "POST",
        "path": "/admin/api/tools/toggle",
        "json": {},
    },
    {
        "name": "approvals.approve.missing_id",
        "method": "POST",
        "path": "/admin/api/tool-approvals/approve",
        "json": {},
    },
    {
        "name": "approvals.deny.missing_id",
        "method": "POST",
        "path": "/admin/api/tool-approvals/deny",
        "json": {},
    },
    {
        "name": "graph.review.missing_fields",
        "method": "POST",
        "path": "/admin/api/graph/review",
        "json": {},
    },
    {
        "name": "config.diff.missing_id",
        "method": "GET",
        "path": "/admin/api/config/diff",
    },
    {
        "name": "config.rollback.missing_snapshot_id",
        "method": "POST",
        "path": "/admin/api/config/rollback",
        "json": {},
    },
]


class _SnapshotAdminRuntime:
    def __init__(self) -> None:
        self.calls: list[dict[str, Any]] = []

    def __getattr__(self, name: str) -> Any:
        if name not in FIXTURES:
            raise AttributeError(name)

        async def record(*args: Any, **kwargs: Any) -> Any:
            self.calls.append(
                {"method": name, "args": copy.deepcopy(list(args)), "kwargs": copy.deepcopy(kwargs)}
            )
            return copy.deepcopy(FIXTURES[name])

        return record


def _admin_app(runtime: _SnapshotAdminRuntime) -> Quart:
    app = Quart("inari_api_contract_snapshot")
    register_admin_routes(
        app,
        lambda: cast(AdminService, runtime),
        AdminSettings(
            enabled=True,
            api_token=TEST_TOKEN,
            console_dir="/missing-contract-console",
        ),
    )
    return app


async def _response_snapshot(response: Response) -> dict[str, Any]:
    raw = await response.get_data()
    decoded = raw.decode("utf-8")
    snapshot: dict[str, Any] = {
        "status": response.status_code,
        "content_type": response.headers.get("content-type"),
        "cache_control": response.headers.get("cache-control"),
    }
    try:
        snapshot["json"] = json.loads(decoded)
    except ValueError:
        snapshot["text"] = decoded
    return snapshot


def _admin_route_inventory(app: Quart) -> list[dict[str, Any]]:
    inventory: list[dict[str, Any]] = []
    for rule in app.url_map.iter_rules():
        if not rule.rule.startswith("/admin/api/"):
            continue
        methods = sorted(rule.methods - {"HEAD", "OPTIONS"})
        for method in methods:
            inventory.append(
                {"endpoint": rule.endpoint, "method": method, "path": rule.rule}
            )
    return sorted(inventory, key=lambda item: (item["path"], item["method"]))


async def _run_scenario(
    client: Any,
    runtime: _SnapshotAdminRuntime,
    spec: dict[str, Any],
) -> dict[str, Any]:
    runtime.calls.clear()
    headers = dict(AUTH) if spec.get("authenticated", True) else {}
    if "content_type" in spec:
        headers["Content-Type"] = spec["content_type"]
    request_snapshot: dict[str, Any] = {
        "method": spec["method"],
        "path": spec["path"],
        "authenticated": spec.get("authenticated", True),
    }
    if "json" in spec:
        request_snapshot["json"] = spec["json"]
        response = await client.open(
            spec["path"], method=spec["method"], headers=headers, json=spec["json"]
        )
    elif "raw_body" in spec:
        request_snapshot["raw_body"] = spec["raw_body"]
        response = await client.open(
            spec["path"], method=spec["method"], headers=headers, data=spec["raw_body"]
        )
    else:
        response = await client.open(spec["path"], method=spec["method"], headers=headers)
    return {
        "name": spec["name"],
        "request": request_snapshot,
        "response": await _response_snapshot(response),
        "service_calls": copy.deepcopy(runtime.calls),
    }


async def build_snapshot() -> dict[str, Any]:
    runtime = _SnapshotAdminRuntime()
    app = _admin_app(runtime)
    client = app.test_client()
    scenarios: list[dict[str, Any]] = []
    for spec in [*SUCCESS_SPECS, *ERROR_SPECS]:
        scenarios.append(await _run_scenario(client, runtime, spec))

    health_app = Quart("inari_health_contract_snapshot")
    register_health_route(health_app)
    health_response = await health_app.test_client().get("/health")
    return {
        "schema_version": 1,
        "description": "Golden responses for Inari /admin/api/* and /health.",
        "update": "Run INARI_UPDATE_API_SNAPSHOT=1 after an intentional contract change.",
        "route_inventory": _admin_route_inventory(app),
        "health": {
            "request": {"method": "GET", "path": "/health"},
            "response": await _response_snapshot(health_response),
        },
        "scenarios": scenarios,
    }


def serialize_snapshot(snapshot: dict[str, Any]) -> str:
    return json.dumps(snapshot, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


class ApiContractSnapshotTest(unittest.IsolatedAsyncioTestCase):
    async def test_golden_http_contract(self) -> None:
        actual = await build_snapshot()
        if os.getenv("INARI_UPDATE_API_SNAPSHOT") == "1":
            SNAPSHOT_PATH.parent.mkdir(parents=True, exist_ok=True)
            SNAPSHOT_PATH.write_text(serialize_snapshot(actual), encoding="utf-8")
            return

        expected = json.loads(SNAPSHOT_PATH.read_text(encoding="utf-8"))
        self.assertEqual(actual, expected)

        success_methods = {
            (scenario["request"]["method"], scenario["request"]["path"].split("?", 1)[0])
            for scenario in actual["scenarios"]
            if scenario["response"]["status"] == 200
        }
        route_methods = {
            (route["method"], route["path"]) for route in actual["route_inventory"]
        }
        self.assertEqual(success_methods, route_methods)
        self.assertTrue(all(scenario["service_calls"] for scenario in actual["scenarios"][: len(SUCCESS_SPECS)]))
        self.assertTrue(all(not scenario["service_calls"] for scenario in actual["scenarios"][len(SUCCESS_SPECS) :]))


if __name__ == "__main__":
    if "--print-snapshot" in sys.argv:
        print(serialize_snapshot(asyncio.run(build_snapshot())), end="")
    else:
        unittest.main()
