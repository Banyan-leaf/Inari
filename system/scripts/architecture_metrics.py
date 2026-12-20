#!/usr/bin/env python3
"""Report long or branch-heavy production functions without failing the build."""

from __future__ import annotations

import argparse
import ast
from dataclasses import asdict, dataclass
import json
from pathlib import Path
from typing import Iterable


@dataclass(frozen=True, slots=True)
class FunctionMetric:
    path: str
    name: str
    line: int
    lines: int
    complexity: int


def _complexity(function: ast.FunctionDef | ast.AsyncFunctionDef) -> int:
    class ComplexityVisitor(ast.NodeVisitor):
        def __init__(self) -> None:
            self.score = 1

        def visit_FunctionDef(self, node: ast.FunctionDef) -> None:
            if node is function:
                self.generic_visit(node)

        def visit_AsyncFunctionDef(self, node: ast.AsyncFunctionDef) -> None:
            if node is function:
                self.generic_visit(node)

        def visit_Lambda(self, node: ast.Lambda) -> None:
            return

        def visit_If(self, node: ast.If) -> None:
            self.score += 1
            self.generic_visit(node)

        def visit_For(self, node: ast.For) -> None:
            self.score += 1
            self.generic_visit(node)

        def visit_AsyncFor(self, node: ast.AsyncFor) -> None:
            self.score += 1
            self.generic_visit(node)

        def visit_While(self, node: ast.While) -> None:
            self.score += 1
            self.generic_visit(node)

        def visit_IfExp(self, node: ast.IfExp) -> None:
            self.score += 1
            self.generic_visit(node)

        def visit_BoolOp(self, node: ast.BoolOp) -> None:
            self.score += max(0, len(node.values) - 1)
            self.generic_visit(node)

        def visit_Try(self, node: ast.Try) -> None:
            self.score += len(node.handlers) + bool(node.orelse) + bool(node.finalbody)
            self.generic_visit(node)

        def visit_Match(self, node: ast.Match) -> None:
            self.score += len(node.cases)
            self.generic_visit(node)

        def _visit_comprehension(self, node: ast.AST) -> None:
            generators = getattr(node, "generators", ())
            self.score += len(generators)
            self.generic_visit(node)

        visit_ListComp = _visit_comprehension
        visit_SetComp = _visit_comprehension
        visit_DictComp = _visit_comprehension
        visit_GeneratorExp = _visit_comprehension

    visitor = ComplexityVisitor()
    visitor.visit(function)
    return visitor.score


def collect_metrics(root: Path) -> list[FunctionMetric]:
    metrics: list[FunctionMetric] = []
    for path in sorted(root.rglob("*.py")):
        relative = path.relative_to(root)
        if "tests" in relative.parts or "__pycache__" in relative.parts:
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
        parents: list[str] = []

        def visit(nodes: Iterable[ast.stmt]) -> None:
            for node in nodes:
                if isinstance(node, ast.ClassDef):
                    parents.append(node.name)
                    visit(node.body)
                    parents.pop()
                elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                    qualified = ".".join((*parents, node.name))
                    metrics.append(
                        FunctionMetric(
                            path=relative.as_posix(),
                            name=qualified,
                            line=node.lineno,
                            lines=(node.end_lineno or node.lineno) - node.lineno + 1,
                            complexity=_complexity(node),
                        )
                    )

        visit(tree.body)
    return metrics


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--max-lines", type=int, default=80)
    parser.add_argument("--max-complexity", type=int, default=18)
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args()

    metrics = collect_metrics(args.root)
    warnings = [
        metric
        for metric in metrics
        if metric.lines > args.max_lines
        or metric.complexity > args.max_complexity
    ]
    warnings.sort(key=lambda item: (-item.complexity, -item.lines, item.path))
    if args.json:
        print(json.dumps([asdict(item) for item in warnings], ensure_ascii=False, indent=2))
    else:
        print(
            f"architecture metrics: functions={len(metrics)} warnings={len(warnings)} "
            f"thresholds=lines>{args.max_lines}, complexity>{args.max_complexity}"
        )
        for metric in warnings:
            print(
                f"WARN {metric.path}:{metric.line} {metric.name} "
                f"lines={metric.lines} complexity={metric.complexity}"
            )
        print("advisory only: warnings do not change the exit code")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
