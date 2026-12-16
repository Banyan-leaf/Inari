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


def _area(path: Path) -> str | None:
    relative = path.relative_to(SYSTEM_ROOT).as_posix()
    for prefix in sorted(FORBIDDEN, key=len, reverse=True):
        if relative == prefix or relative.startswith(prefix + "/"):
            return prefix
    return None


def _imported_modules(path: Path) -> list[tuple[int, str]]:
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
    def test_no_cross_layer_imports(self) -> None:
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
    def test_restored_dawnsys_packages_exist(self) -> None:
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
        source = (
            SYSTEM_ROOT / "adapters/driving/onebot/handlers.py"
        ).read_text(encoding="utf-8")
        self.assertNotIn("on_command", source)
        self.assertNotIn("CommandArg", source)
        self.assertIn("core.router", source)
        self.assertIn("router.route", source)

    def test_chat_service_delegates_context_and_dialog(self) -> None:
        source = (
            SYSTEM_ROOT / "units/ChatUnit/service.py"
        ).read_text(encoding="utf-8")
        self.assertIn("ContextPipeline", source)
        self.assertIn("DialogBuilder", source)
        self.assertNotIn("_build_llm_messages", source)
        self.assertNotIn("_safe_retrieve", source)

    def test_chat_service_delegates_llm_calls(self) -> None:
        source = (
            SYSTEM_ROOT / "units/ChatUnit/service.py"
        ).read_text(encoding="utf-8")
        self.assertIn("LlmService", source)
        self.assertNotIn("_complete_with_retry", source)
        self.assertNotIn("_safe_log_usage", source)
        self.assertNotIn("self._llm.chat", source)

    def test_onebot_handler_uses_injected_chat_module(self) -> None:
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

    def test_route_contract_is_protocol_agnostic(self) -> None:
        from core.router.models import InboundRoute, RouteDecision

        route = InboundRoute(scope="private:1", user_id="1", text="hello")
        decision = RouteDecision(kind="chat", route=route)
        self.assertEqual(decision.kind, "chat")
        self.assertEqual(decision.arguments, ())


if __name__ == "__main__":
    unittest.main()
