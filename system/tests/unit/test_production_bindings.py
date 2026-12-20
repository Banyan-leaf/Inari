"""Production Protocol bindings and composition-root reachability guards."""

from __future__ import annotations

import ast
from pathlib import Path
import unittest

from composition.production_bindings import PRODUCTION_BINDINGS, ProductionBinding


SYSTEM_ROOT = Path(__file__).resolve().parents[2]
PROJECT_ROOT = SYSTEM_ROOT.parent
ROOT_COMPOSITION_MODULES = frozenset(
    {
        "composition.bootstrap",
        "composition.runtime",
        "integrations.astrbot_plugin_inari.main",
    }
)


def _split_reference(reference: str) -> tuple[str, str]:
    module, separator, symbol = reference.partition(":")
    if not separator or not module or not symbol:
        raise AssertionError(f"invalid production binding reference: {reference}")
    return module, symbol


def _module_path(module: str) -> Path:
    parts = module.split(".")
    if parts[0] == "integrations":
        candidates = (
            PROJECT_ROOT.joinpath(*parts).with_suffix(".py"),
            Path("/AstrBot/data/plugins/astrbot_plugin_inari/main.py"),
        )
        return next((path for path in candidates if path.is_file()), candidates[0])
    return SYSTEM_ROOT.joinpath(*parts).with_suffix(".py")


def _module_tree(module: str) -> ast.Module:
    path = _module_path(module)
    if not path.is_file():
        raise AssertionError(f"binding module does not exist: {module} ({path})")
    return ast.parse(path.read_text(encoding="utf-8"), filename=str(path))


def _class_node(reference: str) -> ast.ClassDef:
    module, symbol = _split_reference(reference)
    for node in _module_tree(module).body:
        if isinstance(node, ast.ClassDef) and node.name == symbol:
            return node
    raise AssertionError(f"binding class does not exist: {reference}")


def _declared_methods(class_node: ast.ClassDef) -> set[str]:
    return {
        node.name
        for node in class_node.body
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef))
        and not node.name.startswith("_")
        and not any(
            isinstance(decorator, ast.Name) and decorator.id == "property"
            for decorator in node.decorator_list
        )
    }


def _called_symbols(module: str) -> set[str]:
    symbols: set[str] = set()
    for node in ast.walk(_module_tree(module)):
        if not isinstance(node, ast.Call):
            continue
        symbols.update(
            child.id for child in ast.walk(node.func) if isinstance(child, ast.Name)
        )
        symbols.update(
            child.attr
            for child in ast.walk(node.func)
            if isinstance(child, ast.Attribute)
        )
    return symbols


def _declared_protocols() -> set[str]:
    protocols: set[str] = set()
    ports_root = SYSTEM_ROOT / "ports"
    for path in ports_root.rglob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        module = ".".join(path.with_suffix("").relative_to(SYSTEM_ROOT).parts)
        for node in tree.body:
            if not isinstance(node, ast.ClassDef):
                continue
            if any(ast.unparse(base) == "Protocol" for base in node.bases):
                protocols.add(f"{module}:{node.name}")
    return protocols


class ProductionBindingsTest(unittest.TestCase):
    def test_every_protocol_has_exactly_one_production_binding(self) -> None:
        ports = [binding.port for binding in PRODUCTION_BINDINGS]
        self.assertEqual(len(ports), len(set(ports)), "duplicate port binding")
        self.assertSetEqual(set(ports), _declared_protocols())

    def test_binding_symbols_exist_and_are_constructed_by_a_root(self) -> None:
        for binding in PRODUCTION_BINDINGS:
            with self.subTest(port=binding.port):
                _class_node(binding.port)
                _, implementation_symbol = _split_reference(binding.implementation)
                _class_node(binding.implementation)
                self.assertIn(binding.wired_in, ROOT_COMPOSITION_MODULES)
                self.assertIn(
                    implementation_symbol,
                    _called_symbols(binding.wired_in),
                    f"{binding.implementation} is not constructed in {binding.wired_in}",
                )

    def test_implementations_declare_each_port_method(self) -> None:
        for binding in PRODUCTION_BINDINGS:
            with self.subTest(port=binding.port):
                required = _declared_methods(_class_node(binding.port))
                implemented = _declared_methods(_class_node(binding.implementation))
                self.assertSetEqual(
                    required - implemented,
                    set(),
                    f"{binding.implementation} misses direct methods from {binding.port}",
                )

    def test_manifest_values_are_immutable_records(self) -> None:
        self.assertTrue(PRODUCTION_BINDINGS)
        self.assertTrue(
            all(isinstance(binding, ProductionBinding) for binding in PRODUCTION_BINDINGS)
        )


if __name__ == "__main__":
    unittest.main()
