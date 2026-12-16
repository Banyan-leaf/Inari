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

    def test_onebot_handler_is_protocol_adapter(self) -> None:
        """测试用例：test_onebot_handler_is_protocol_adapter。"""
        source = (
            SYSTEM_ROOT / "adapters/driving/onebot/handlers.py"
        ).read_text(encoding="utf-8")
        self.assertNotIn("on_command", source)
        self.assertNotIn("CommandArg", source)
        self.assertIn("core.router", source)
        self.assertIn("router.route", source)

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

    def test_onebot_handler_uses_injected_chat_module(self) -> None:
        """测试用例：test_onebot_handler_uses_injected_chat_module。"""
        source = (
            SYSTEM_ROOT / "adapters/driving/onebot/handlers.py"
        ).read_text(encoding="utf-8")
        self.assertNotIn("ChatScheduler", source)
        self.assertIn("from ports.chat_module import ChatScenario", source)
        self.assertIn("chat_module.submit", source)
        self.assertNotIn("from verticals", source)
        self.assertFalse(
            (SYSTEM_ROOT / "adapters/driving/onebot/scheduler.py").exists(),
            "scheduler implementation must live in units/SchedulerUnit",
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


if __name__ == "__main__":
    unittest.main()
