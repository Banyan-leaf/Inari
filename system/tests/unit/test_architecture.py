#!/usr/bin/env python3
# Inari · test_architecture
# 文件：system/tests/unit/test_architecture.py
# 版本：随 Inari 仓库统一管理
# 依赖：ast, core.router.models, pathlib, unittest
# 联动：无直接导入方
# 层级：Test — 单元/集成测试

"""测试模块：system/tests/unit/test_architecture.py。"""
from __future__ import annotations

import ast
from pathlib import Path
import re
import unittest

SYSTEM_ROOT = Path(__file__).resolve().parents[2]

FORBIDDEN = {
    "ports": ("core", "units", "adapters", "composition", "shared"),
    "core": ("units", "adapters", "composition"),
    "units": ("adapters", "composition"),
    "adapters/driving": ("composition", "units", "verticals", "adapters.driven"),
    "adapters/driven": ("composition", "adapters.driving", "units"),
    "shared": ("core", "units", "adapters", "composition"),
    "verticals": ("adapters", "composition"),
}


# ============================================================================
# 1. 主要实现
# ============================================================================
def _area(path: Path) -> str | None:
    """_area：test_architecture的内部辅助操作。

    Args:
        path: 参数。（Path）

    Returns:
        str | None。
    """
    relative = path.relative_to(SYSTEM_ROOT).as_posix()
    for prefix in sorted(FORBIDDEN, key=len, reverse=True):
        if relative == prefix or relative.startswith(prefix + "/"):
            return prefix
    return None


def _imported_modules(path: Path) -> list[tuple[int, str]]:
    """_imported_modules：test_architecture的内部辅助操作。

    Args:
        path: 参数。（Path）

    Returns:
        list[tuple[int, str]]。
    """
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    modules: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                modules.append((node.lineno, alias.name))
        elif isinstance(node, ast.ImportFrom):
            if node.level or not node.module:
                continue
            modules.append((node.lineno, node.module))
    return modules


class ArchitectureBoundaryTest(unittest.TestCase):
    """ArchitectureBoundaryTest：测试用例集合。"""
    def test_no_cross_layer_imports(self) -> None:
        """测试用例：test_no_cross_layer_imports。"""
        violations: list[str] = []
        for path in sorted(SYSTEM_ROOT.rglob("*.py")):
            if "tests" in path.relative_to(SYSTEM_ROOT).parts or "__pycache__" in path.parts:
                continue
            area = _area(path)
            if area is None:
                continue
            forbidden = FORBIDDEN[area]
            for line, module in _imported_modules(path):
                if any(module == root or module.startswith(root + ".") for root in forbidden):
                    violations.append(
                        f"{path.relative_to(SYSTEM_ROOT)}:{line}: {module} violates {area}"
                    )
        self.assertEqual(violations, [], "architecture boundary violations:\n" + "\n".join(violations))

    def test_units_do_not_import_asyncpg_or_hold_database_pools(self) -> None:
        """Use-case units depend on repository ports, never raw database clients."""

        violations: list[str] = []
        for path in sorted((SYSTEM_ROOT / "units").rglob("*.py")):
            relative = path.relative_to(SYSTEM_ROOT)
            for line, module in _imported_modules(path):
                if module == "asyncpg" or module.startswith("asyncpg."):
                    violations.append(f"{relative}:{line}: imports {module}")
            source = path.read_text(encoding="utf-8")
            if "self._pool" in source or ".acquire()" in source:
                violations.append(f"{relative}: holds or acquires a database pool")
        self.assertEqual(
            violations,
            [],
            "units must use repository ports instead of asyncpg:\n"
            + "\n".join(violations),
        )

    def test_core_does_not_probe_optional_capabilities_with_getattr(self) -> None:
        """Core capabilities must be explicit Protocol methods, not runtime probes."""

        violations: list[str] = []
        for path in sorted((SYSTEM_ROOT / "core").rglob("*.py")):
            tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
            for node in ast.walk(tree):
                if (
                    isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Name)
                    and node.func.id == "getattr"
                ):
                    violations.append(
                        f"{path.relative_to(SYSTEM_ROOT)}:{node.lineno}: getattr"
                    )
        self.assertEqual(
            violations,
            [],
            "core must use explicit Protocol capabilities:\n" + "\n".join(violations),
        )


class DawnSysResponsibilityContractTest(unittest.TestCase):
    """DawnSysResponsibilityContractTest：测试用例集合。"""
    def test_restored_dawnsys_packages_exist(self) -> None:
        """测试用例：test_restored_dawnsys_packages_exist。"""
        required = [
            "core/router",
            "core/utils",
            "units/LlmUnit",
            "units/SchedulerUnit",
            "verticals/ChatModule",
            "ports/db",
        ]
        for relative in required:
            package = SYSTEM_ROOT / relative / "__init__.py"
            self.assertTrue(package.exists(), f"missing DawnSys-aligned package: {relative}")

    def test_core_is_protocol_independent(self) -> None:
        """测试用例：test_core_is_protocol_independent。"""
        forbidden = {"nonebot", "asyncpg", "neo4j", "httpx", "fastapi", "adapters", "composition", "units"}
        violations: list[str] = []
        for path in sorted((SYSTEM_ROOT / "core").rglob("*.py")):
            for line, module in _imported_modules(path):
                if any(module == root or module.startswith(root + ".") for root in forbidden):
                    violations.append(
                        f"{path.relative_to(SYSTEM_ROOT)}:{line}: {module}"
                    )
        self.assertEqual(violations, [], "core must stay protocol-independent:\n" + "\n".join(violations))

    def test_message_dispatcher_is_protocol_adapter(self) -> None:
        """测试用例：消息分发只依赖协议无关路由器。"""
        source = (
            SYSTEM_ROOT / "adapters/driving/message_dispatcher.py"
        ).read_text(encoding="utf-8")
        self.assertNotIn("nonebot", source)
        self.assertNotIn("astrbot", source)
        self.assertIn("core.router", source)
        self.assertIn("self._router.route", source)

    def test_chat_service_delegates_context_and_dialog(self) -> None:
        """测试用例：test_chat_service_delegates_context_and_dialog。"""
        source = (
            SYSTEM_ROOT / "units/ChatUnit/service.py"
        ).read_text(encoding="utf-8")
        self.assertIn("ContextPipeline", source)
        self.assertIn("DialogBuilder", source)
        self.assertNotIn("_build_llm_messages", source)
        self.assertNotIn("_safe_retrieve", source)

    def test_chat_service_delegates_llm_calls(self) -> None:
        """测试用例：test_chat_service_delegates_llm_calls。"""
        source = (
            SYSTEM_ROOT / "units/ChatUnit/service.py"
        ).read_text(encoding="utf-8")
        self.assertIn("LlmService", source)
        self.assertNotIn("_complete_with_retry", source)
        self.assertNotIn("_safe_log_usage", source)
        self.assertNotIn("self._llm.chat", source)

    def test_message_dispatcher_is_framework_independent(self) -> None:
        """测试用例：分发层不导入机器人框架，不直接创建调度器。"""
        source = (
            SYSTEM_ROOT / "adapters/driving/message_dispatcher.py"
        ).read_text(encoding="utf-8")
        self.assertNotIn("ChatScheduler", source)
        self.assertNotIn("from verticals", source)
        self.assertNotIn("nonebot", source)
        self.assertFalse(
            (SYSTEM_ROOT / "adapters/driving/onebot").exists(),
            "OneBot/NoneBot driving adapter must be removed",
        )

    def test_dialog_builder_has_identity_context(self) -> None:
        """测试用例：test_dialog_builder_has_identity_context。"""
        source = (
            SYSTEM_ROOT / "core/dialog/builder.py"
        ).read_text(encoding="utf-8")
        self.assertIn("current_speaker", source)
        self.assertIn("ActorIdentity", source)
        self.assertIn("clean_display_name", source)

    def test_route_contract_is_protocol_agnostic(self) -> None:
        """测试用例：test_route_contract_is_protocol_agnostic。"""
        from core.router.models import InboundRoute, RouteDecision

        route = InboundRoute(scope="private:1", user_id="1", text="hello")
        decision = RouteDecision(kind="chat", route=route)
        self.assertEqual(decision.kind, "chat")
        self.assertEqual(decision.arguments, ())

    def test_admin_http_calls_are_declared_by_port(self) -> None:
        """HTTP adapter 使用的所有 admin 方法必须由 AdminService 声明。"""
        adapter_source = (
            SYSTEM_ROOT / "adapters/driving/http/admin.py"
        ).read_text(encoding="utf-8")
        used = set(re.findall(r"runtime\.(admin_[a-zA-Z0-9_]+)", adapter_source))
        tree = ast.parse(
            (SYSTEM_ROOT / "ports/db/admin.py").read_text(encoding="utf-8")
        )
        protocol = next(
            node
            for node in tree.body
            if isinstance(node, ast.ClassDef) and node.name == "AdminService"
        )
        declared = {
            node.name
            for node in protocol.body
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        }
        self.assertEqual(
            used - declared,
            set(),
            "admin HTTP adapter calls methods missing from AdminService",
        )

    def test_context_pipeline_does_not_probe_store_capabilities(self) -> None:
        """上下文扩展能力必须通过端口注入，不得用 getattr 偷渡。"""
        source = (
            SYSTEM_ROOT / "core/context/pipeline.py"
        ).read_text(encoding="utf-8")
        for method in (
            "resolve_identity_mentions",
            "list_user_memory_scopes",
            "recent_user_messages_excluding_scope",
            "recent_group_messages_for_user",
        ):
            self.assertNotIn(f'getattr(self._store, "{method}"', source)

    def test_admin_unit_does_not_hold_database_pool_or_sql(self) -> None:
        """Admin 用例只能通过 repository 获取向量重建候选。"""

        facade_source = (
            SYSTEM_ROOT / "units/AdminUnit/service.py"
        ).read_text(encoding="utf-8")
        memory_source = (
            SYSTEM_ROOT / "units/AdminUnit/memory_service.py"
        ).read_text(encoding="utf-8")
        combined = facade_source + memory_source
        self.assertNotIn("self._pool", combined)
        self.assertNotIn("SELECT id, scope_type", combined)
        self.assertIn("self._memory_admin.reindex_embeddings", facade_source)
        self.assertIn("list_embedding_reindex_candidates", memory_source)

    def test_admin_service_is_a_domain_facade(self) -> None:
        """兼容 AdminService 必须把已拆领域委派给专用服务。"""

        source = (
            SYSTEM_ROOT / "units/AdminUnit/service.py"
        ).read_text(encoding="utf-8")
        for dependency in (
            "MemoryAdminService",
            "GraphAdminService",
            "McpAdminService",
            "ToolAdminService",
            "ConfigAdminService",
            "ObservabilityAdminService",
        ):
            self.assertIn(dependency, source)
        self.assertIn("self._memory_admin.update_memory", source)
        self.assertIn("self._graph_admin.review", source)
        self.assertIn("self._mcp_admin.refresh", source)
        self.assertIn("self._tool_admin.set_policy", source)
        self.assertIn("self._config_admin.rollback", source)
        self.assertIn("self._observability_admin.overview", source)

    def test_message_dispatcher_delegates_commands_to_scenario(self) -> None:
        """消息 adapter 不应继续承载记忆、审批和身份命令编排。"""

        dispatcher_source = (
            SYSTEM_ROOT / "adapters/driving/message_dispatcher.py"
        ).read_text(encoding="utf-8")
        scenario_source = (
            SYSTEM_ROOT / "verticals/CommandScenario/service.py"
        ).read_text(encoding="utf-8")
        self.assertIn("CommandScenario", dispatcher_source)
        self.assertIn("self._command_scenario.dispatch", dispatcher_source)
        self.assertNotIn("async def _dispatch_command", dispatcher_source)
        self.assertIn("class CommandScenarioService", scenario_source)
        self.assertIn("approve_tool_with_resume", scenario_source)

    def test_astrbot_run_studio_logic_is_delegated_to_scenario(self) -> None:
        """AstrBot integration 只翻译请求与文件发送，不编排授权步骤。"""

        integration_candidates = (
            SYSTEM_ROOT.parent / "integrations/astrbot_plugin_inari/main.py",
            Path("/AstrBot/data/plugins/astrbot_plugin_inari/main.py"),
        )
        integration_path = next(
            path for path in integration_candidates if path.is_file()
        )
        integration_source = integration_path.read_text(encoding="utf-8")
        scenario_source = (
            SYSTEM_ROOT / "verticals/RunStudioScenario/service.py"
        ).read_text(encoding="utf-8")
        self.assertIn("RunStudioScenario", integration_source)
        self.assertIn("_AstrBotRunStudioDelivery", integration_source)
        self.assertNotIn("parse_command", integration_source)
        self.assertNotIn("RUN_STUDIO_HELP_TEXT", integration_source)
        self.assertNotIn(".create_package(", integration_source)
        self.assertNotIn(".sign_license(", integration_source)
        self.assertIn("class RunStudioScenario", scenario_source)
        self.assertIn("await delivery.send_file", scenario_source)

    def test_memory_facade_delegates_conversation_usage_and_turn_jobs(self) -> None:
        """Memory façade 不应重新吸收已拆分能力的 SQL。"""

        facade_source = (
            SYSTEM_ROOT / "adapters/driven/persistence/postgres_memory.py"
        ).read_text(encoding="utf-8")
        turn_source = (
            SYSTEM_ROOT / "adapters/driven/persistence/postgres_turn_jobs.py"
        ).read_text(encoding="utf-8")
        usage_source = (
            SYSTEM_ROOT / "adapters/driven/persistence/postgres_usage.py"
        ).read_text(encoding="utf-8")
        conversation_source = (
            SYSTEM_ROOT / "adapters/driven/persistence/postgres_conversation.py"
        ).read_text(encoding="utf-8")
        identity_source = (
            SYSTEM_ROOT / "adapters/driven/persistence/postgres_identity.py"
        ).read_text(encoding="utf-8")
        self.assertIn("PostgresConversationRepository", facade_source)
        self.assertIn("PostgresIdentityRepository", facade_source)
        self.assertIn("PostgresTurnJobRepository", facade_source)
        self.assertIn("PostgresUsageRepository", facade_source)
        self.assertIn("self._conversation.add_message", facade_source)
        self.assertIn("self._conversation.upsert_summary", facade_source)
        self.assertIn("self._identity.resolve_identity_mentions", facade_source)
        self.assertIn("self._identity.upsert_user_alias", facade_source)
        self.assertIn("self._turn_jobs.claim_turn_job", facade_source)
        self.assertIn("self._usage.log_llm_usage", facade_source)
        self.assertNotIn("INSERT INTO messages", facade_source)
        self.assertNotIn("INSERT INTO conversation_summaries", facade_source)
        self.assertNotIn("INSERT INTO user_aliases", facade_source)
        self.assertNotIn("INSERT INTO turn_jobs", facade_source)
        self.assertNotIn("INSERT INTO llm_usage_logs", facade_source)
        self.assertNotIn("INSERT INTO retrieval_logs", facade_source)
        self.assertIn("FOR UPDATE SKIP LOCKED", turn_source)
        self.assertIn("INSERT INTO messages", conversation_source)
        self.assertIn("INSERT INTO conversation_summaries", conversation_source)
        self.assertIn("INSERT INTO user_aliases", identity_source)
        self.assertIn("INSERT INTO llm_usage_logs", usage_source)

    def test_memory_facade_delegates_mutation_transactions(self) -> None:
        """Memory 失活、supersession 与 graph side effects 必须同处 mutation 事务。"""

        facade_source = (
            SYSTEM_ROOT / "adapters/driven/persistence/postgres_memory.py"
        ).read_text(encoding="utf-8")
        mutation_source = (
            SYSTEM_ROOT
            / "adapters/driven/persistence/postgres_memory_mutations.py"
        ).read_text(encoding="utf-8")
        self.assertIn("PostgresMemoryMutationRepository", facade_source)
        self.assertIn("self._mutations.supersede_memory", facade_source)
        self.assertIn("self._mutations.deactivate_memory", facade_source)
        self.assertIn("self._mutations.forget_memories", facade_source)
        self.assertNotIn("INSERT INTO graph_outbox", facade_source)
        self.assertNotIn("async with conn.transaction()", facade_source)
        self.assertIn("INSERT INTO graph_outbox", mutation_source)
        self.assertIn("UPDATE graph_relations r", mutation_source)
        self.assertGreaterEqual(
            mutation_source.count("async with conn.transaction()"), 3
        )

    def test_memory_facade_delegates_read_only_queries(self) -> None:
        """Memory façade 只组合能力仓储，不再持有 SQL 或连接池。"""

        facade_source = (
            SYSTEM_ROOT / "adapters/driven/persistence/postgres_memory.py"
        ).read_text(encoding="utf-8")
        query_source = (
            SYSTEM_ROOT
            / "adapters/driven/persistence/postgres_memory_queries.py"
        ).read_text(encoding="utf-8")
        self.assertIn("PostgresMemoryQueryRepository", facade_source)
        self.assertIn("self._queries.find_exact_memory", facade_source)
        self.assertIn("self._queries.vector_search", facade_source)
        self.assertIn("self._queries.keyword_search", facade_source)
        self.assertIn("self._queries.list_memories", facade_source)
        self.assertIn("self._queries.get_memory", facade_source)
        self.assertIn(
            "self._queries.list_embedding_reindex_candidates", facade_source
        )
        self.assertNotIn("self._pool", facade_source)
        self.assertNotIn("FROM memories", facade_source)
        self.assertNotIn("INSERT INTO memories", facade_source)
        self.assertNotIn("UPDATE memories", facade_source)
        self.assertNotIn("async with conn.transaction()", facade_source)
        self.assertIn("FROM memories", query_source)
        self.assertIn("CROSS JOIN unnest($3::text[])", query_source)
        self.assertNotIn("INSERT INTO memories", query_source)
        self.assertNotIn("UPDATE memories", query_source)

    def test_graph_facade_delegates_read_only_queries(self) -> None:
        """Graph façade 不应重新吸收已拆出的只读查询 SQL。"""

        facade_source = (
            SYSTEM_ROOT / "adapters/driven/persistence/postgres_graph.py"
        ).read_text(encoding="utf-8")
        query_source = (
            SYSTEM_ROOT / "adapters/driven/persistence/postgres_graph_query.py"
        ).read_text(encoding="utf-8")
        self.assertIn("PostgresGraphQueryRepository", facade_source)
        self.assertIn("self._queries.list_entities", facade_source)
        self.assertIn("self._queries.get_memory_graph_data", facade_source)
        self.assertIn("self._queries.search_seed_entities", facade_source)
        self.assertNotIn("SELECT DISTINCT e.*", facade_source)
        self.assertNotIn("CROSS JOIN unnest($3::text[])", facade_source)
        self.assertIn("SELECT DISTINCT e.*", query_source)
        self.assertIn("CROSS JOIN unnest($3::text[])", query_source)
        self.assertNotIn("FOR UPDATE SKIP LOCKED", facade_source)

    def test_graph_facade_delegates_job_state_machines(self) -> None:
        """Graph extraction 与 outbox claim 事务必须整体位于专用 repository。"""

        facade_source = (
            SYSTEM_ROOT / "adapters/driven/persistence/postgres_graph.py"
        ).read_text(encoding="utf-8")
        extract_source = (
            SYSTEM_ROOT
            / "adapters/driven/persistence/postgres_graph_extract_jobs.py"
        ).read_text(encoding="utf-8")
        outbox_source = (
            SYSTEM_ROOT / "adapters/driven/persistence/postgres_graph_outbox.py"
        ).read_text(encoding="utf-8")
        self.assertIn("PostgresGraphExtractJobRepository", facade_source)
        self.assertIn("PostgresGraphOutboxRepository", facade_source)
        self.assertIn("self._extract_jobs.claim_graph_extract_job", facade_source)
        self.assertIn("self._outbox.claim_graph_outbox", facade_source)
        self.assertNotIn("FROM graph_extract_jobs\n                    WHERE status", facade_source)
        self.assertNotIn("FROM graph_outbox\n                    WHERE status", facade_source)
        self.assertIn("FOR UPDATE SKIP LOCKED", extract_source)
        self.assertIn("FOR UPDATE SKIP LOCKED", outbox_source)
        self.assertIn("async with conn.transaction()", extract_source)
        self.assertIn("async with conn.transaction()", outbox_source)

    def test_graph_facade_delegates_write_transactions(self) -> None:
        """Graph save/reset/review 跨表事务必须整体位于 write repository。"""

        facade_source = (
            SYSTEM_ROOT / "adapters/driven/persistence/postgres_graph.py"
        ).read_text(encoding="utf-8")
        write_source = (
            SYSTEM_ROOT / "adapters/driven/persistence/postgres_graph_write.py"
        ).read_text(encoding="utf-8")
        self.assertIn("PostgresGraphWriteRepository", facade_source)
        self.assertIn("self._writes.save_graph", facade_source)
        self.assertIn("self._writes.reset_memory_graph", facade_source)
        self.assertIn("self._writes.review_relation", facade_source)
        self.assertNotIn("INSERT INTO graph_entities", facade_source)
        self.assertNotIn("INSERT INTO graph_relations", facade_source)
        self.assertNotIn("INSERT INTO graph_outbox", facade_source)
        self.assertNotIn("async with conn.transaction()", facade_source)
        self.assertIn("INSERT INTO graph_entities", write_source)
        self.assertIn("INSERT INTO graph_relations", write_source)
        self.assertGreaterEqual(
            write_source.count("async with conn.transaction()"), 3
        )

    def test_admin_facade_delegates_observability_queries(self) -> None:
        """Admin façade 不应重新吸收 dashboard 与审计查询 SQL。"""

        facade_source = (
            SYSTEM_ROOT / "adapters/driven/persistence/postgres_admin.py"
        ).read_text(encoding="utf-8")
        observability_source = (
            SYSTEM_ROOT
            / "adapters/driven/persistence/postgres_admin_observability.py"
        ).read_text(encoding="utf-8")
        self.assertIn("PostgresAdminObservabilityRepository", facade_source)
        self.assertIn("self._observability.overview", facade_source)
        self.assertIn("self._observability.list_jobs", facade_source)
        self.assertIn("self._observability.list_approvals", facade_source)
        self.assertIn("self._observability.usage_summary", facade_source)
        self.assertNotIn("date_trunc('day', created_at)", facade_source)
        self.assertNotIn("FROM turn_jobs GROUP BY status", facade_source)
        self.assertIn("date_trunc('day', created_at)", observability_source)
        self.assertIn("FROM turn_jobs GROUP BY status", observability_source)
        self.assertNotIn("async with conn.transaction()", facade_source)

    def test_admin_facade_delegates_mcp_registry(self) -> None:
        """Admin façade 不应重新吸收 MCP 配置与 discovery cache SQL。"""

        facade_source = (
            SYSTEM_ROOT / "adapters/driven/persistence/postgres_admin.py"
        ).read_text(encoding="utf-8")
        registry_source = (
            SYSTEM_ROOT / "adapters/driven/persistence/postgres_mcp_registry.py"
        ).read_text(encoding="utf-8")
        self.assertIn("PostgresMcpRegistryRepository", facade_source)
        self.assertIn("self._mcp_registry.upsert_mcp_server", facade_source)
        self.assertIn("self._mcp_registry.replace_mcp_tools", facade_source)
        self.assertNotIn("pgp_sym_encrypt", facade_source)
        self.assertNotIn("INSERT INTO mcp_servers", facade_source)
        self.assertNotIn("INSERT INTO mcp_tools", facade_source)
        self.assertIn("pgp_sym_encrypt", registry_source)
        self.assertIn("INSERT INTO mcp_servers", registry_source)
        self.assertIn("async with conn.transaction()", registry_source)

    def test_admin_facade_delegates_config_persistence(self) -> None:
        """Admin façade 不应重新吸收 tool config 与 audit SQL。"""

        facade_source = (
            SYSTEM_ROOT / "adapters/driven/persistence/postgres_admin.py"
        ).read_text(encoding="utf-8")
        config_source = (
            SYSTEM_ROOT / "adapters/driven/persistence/postgres_admin_config.py"
        ).read_text(encoding="utf-8")
        self.assertIn("PostgresAdminConfigRepository", facade_source)
        self.assertIn("self._config.replace_tool_toggles", facade_source)
        self.assertIn("self._config.insert_config_snapshot", facade_source)
        self.assertIn("self._config.record_admin_audit", facade_source)
        self.assertNotIn("INSERT INTO tool_settings", facade_source)
        self.assertNotIn("INSERT INTO admin_audit_logs", facade_source)
        self.assertIn("INSERT INTO tool_settings", config_source)
        self.assertIn("INSERT INTO admin_audit_logs", config_source)
        self.assertIn("async with conn.transaction()", config_source)

    def test_admin_facade_delegates_memory_listing(self) -> None:
        """Admin façade 不应直接查询 memory read model。"""

        facade_source = (
            SYSTEM_ROOT / "adapters/driven/persistence/postgres_admin.py"
        ).read_text(encoding="utf-8")
        memory_source = (
            SYSTEM_ROOT / "adapters/driven/persistence/postgres_admin_memory.py"
        ).read_text(encoding="utf-8")
        self.assertIn("PostgresAdminMemoryRepository", facade_source)
        self.assertIn("self._memory.list_memories", facade_source)
        self.assertNotIn("FROM memories", facade_source)
        self.assertIn("FROM memories", memory_source)


if __name__ == "__main__":
    unittest.main()
