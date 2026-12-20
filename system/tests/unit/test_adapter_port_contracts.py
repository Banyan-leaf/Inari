"""Driving-adapter calls must stay inside their declared port contracts."""

from __future__ import annotations

import ast
from dataclasses import dataclass
from pathlib import Path
import unittest


SYSTEM_ROOT = Path(__file__).resolve().parents[2]


@dataclass(frozen=True, slots=True)
class AdapterBinding:
    source: str
    receiver: str
    port_module: str
    port_name: str


ADAPTER_BINDINGS: tuple[AdapterBinding, ...] = (
    AdapterBinding(
        "adapters/driving/message_dispatcher.py",
        "self._responder",
        "ports/chat.py",
        "ChatResponder",
    ),
    AdapterBinding(
        "adapters/driving/message_dispatcher.py",
        "self._chat_module",
        "ports/chat_module.py",
        "ChatScenario",
    ),
    AdapterBinding(
        "adapters/driving/message_dispatcher.py",
        "self._command_scenario",
        "ports/command_scenario.py",
        "CommandScenario",
    ),
    AdapterBinding(
        "adapters/driving/message_dispatcher.py",
        "profile",
        "ports/profile.py",
        "ProfileServicePort",
    ),
    *(
        AdapterBinding(
            f"adapters/driving/http/{name}",
            "runtime",
            "ports/db/admin.py",
            "AdminService",
        )
        for name in (
            "admin_config_routes.py",
            "admin_graph_routes.py",
            "admin_mcp_routes.py",
            "admin_memory_routes.py",
            "admin_observability_routes.py",
            "admin_tool_routes.py",
        )
    ),
)


def _dotted_name(node: ast.expr) -> str | None:
    if isinstance(node, ast.Name):
        return node.id
    if isinstance(node, ast.Attribute):
        parent = _dotted_name(node.value)
        return f"{parent}.{node.attr}" if parent else None
    return None


def _calls_for_receiver(path: Path, receiver: str) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    calls: set[str] = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
            continue
        if _dotted_name(node.func.value) == receiver:
            calls.add(node.func.attr)
    return calls


def _protocol_methods(module: str, name: str) -> set[str]:
    path = SYSTEM_ROOT / module
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    protocol = next(
        node
        for node in tree.body
        if isinstance(node, ast.ClassDef) and node.name == name
    )
    return {
        node.name
        for node in protocol.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and not node.name.startswith("_")
    }


class AdapterPortContractsTest(unittest.TestCase):
    def test_all_tracked_adapter_calls_are_declared_by_ports(self) -> None:
        """Every call through a driving dependency is declared by its Protocol."""

        for binding in ADAPTER_BINDINGS:
            with self.subTest(source=binding.source, receiver=binding.receiver):
                used = _calls_for_receiver(
                    SYSTEM_ROOT / binding.source, binding.receiver
                )
                declared = _protocol_methods(binding.port_module, binding.port_name)
                self.assertTrue(used, f"stale adapter binding: {binding}")
                self.assertSetEqual(
                    used - declared,
                    set(),
                    f"{binding.source}:{binding.receiver} calls methods missing "
                    f"from {binding.port_name}",
                )

    def test_every_admin_route_module_is_covered(self) -> None:
        """A newly added Admin route group cannot bypass contract inspection."""

        route_files = {
            path.relative_to(SYSTEM_ROOT).as_posix()
            for path in (SYSTEM_ROOT / "adapters/driving/http").glob(
                "admin_*_routes.py"
            )
        }
        covered = {
            binding.source
            for binding in ADAPTER_BINDINGS
            if binding.receiver == "runtime"
        }
        self.assertSetEqual(covered, route_files)

    def test_binding_manifest_has_no_duplicate_receivers(self) -> None:
        keys = [(binding.source, binding.receiver) for binding in ADAPTER_BINDINGS]
        self.assertEqual(len(keys), len(set(keys)))


if __name__ == "__main__":
    unittest.main()
