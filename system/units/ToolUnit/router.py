#!/usr/bin/env python3
# Inari · 工具路由器：在可见工具较多时，按用户需求选出少量候选工具
# 文件：system/units/ToolUnit/router.py
# 版本：随 Inari 仓库统一管理
# 依赖：dataclasses, ports.tools, re, typing
# 联动：被 tests.unit.test_tool_router, units.ToolUnit.manager 导入
# 层级：L2 — 业务单元
"""工具路由器：在可见工具较多时，按用户需求选出少量候选工具。"""

from __future__ import annotations

from dataclasses import dataclass
import re
from typing import Sequence

from ports.tools import ToolManifest


# ============================================================================
# 1. 主要实现
# ============================================================================
@dataclass(frozen=True, slots=True)
class ToolRouteResult:
    """ToolRouteResult：工具路由器：在可见工具较多时，按用户需求选出少量候选工具。"""
    query: str
    total: int
    selected: tuple[str, ...]
    scores: dict[str, int]


class ToolRouter:
    """ToolRouter：工具路由器：在可见工具较多时，按用户需求选出少量候选工具。"""
    def __init__(self, *, limit: int = 8, min_tools: int = 12) -> None:
        """初始化实例。"""
        self._limit = max(1, int(limit))
        self._min_tools = max(1, int(min_tools))

    def select(
        self, query: str, manifests: Sequence[ToolManifest]
    ) -> ToolRouteResult:
        """select：实现工具路由器：在可见工具较多时，按用户需求选出少量候选工具对应逻辑。

        Args:
            query: 参数。（str）
            manifests: 参数。（Sequence[ToolManifest]）

        Returns:
            ToolRouteResult。
        """
        total = len(manifests)
        if total <= self._limit or total <= self._min_tools:
            names = tuple(manifest.name for manifest in manifests)
            return ToolRouteResult(query=query, total=total, selected=names, scores={})
        terms = self._terms(query)
        scored: list[tuple[int, int, str]] = []
        scores: dict[str, int] = {}
        for index, manifest in enumerate(manifests):
            score = self._score(query, terms, manifest)
            scores[manifest.name] = score
            scored.append((score, index, manifest.name))
        ranked = sorted(scored, key=lambda item: (-item[0], item[1]))
        selected = [name for score, _, name in ranked if score > 0][: self._limit]
        if len(selected) < self._limit:
            chosen = set(selected)
            for _, _, name in scored:
                if name not in chosen:
                    selected.append(name)
                    chosen.add(name)
                if len(selected) >= self._limit:
                    break
        return ToolRouteResult(
            query=query,
            total=total,
            selected=tuple(selected[: self._limit]),
            scores=scores,
        )

    @staticmethod
    def _terms(query: str) -> set[str]:
        """_terms：工具路由器：在可见工具较多时，按用户需求选出少量候选工具的内部辅助操作。

        Args:
            query: 参数。（str）

        Returns:
            set[str]。
        """
        text = query.strip().lower()
        if not text:
            return set()
        terms = set(re.findall(r"[a-z0-9_]{2,}", text))
        for chunk in re.findall(r"[\u4e00-\u9fff]+", text):
            terms.add(chunk)
            for size in (2, 3, 4):
                for index in range(0, max(0, len(chunk) - size + 1)):
                    terms.add(chunk[index : index + size])
        return terms

    def _score(self, query: str, terms: set[str], manifest: ToolManifest) -> int:
        """_score：工具路由器：在可见工具较多时，按用户需求选出少量候选工具的内部辅助操作。

        Args:
            query: 参数。（str）
            terms: 参数。（set[str]）
            manifest: 参数。（ToolManifest）

        Returns:
            int。
        """
        name = manifest.name.lower()
        tags = " ".join(str(tag).lower() for tag in manifest.tags)
        when_to_use = manifest.when_to_use.lower()
        positive = " ".join(
            [
                name,
                manifest.description.lower(),
                manifest.category.lower(),
                tags,
                when_to_use,
                manifest.returns.lower(),
                " ".join(example.request.lower() for example in manifest.examples),
            ]
        )
        query_lower = query.strip().lower()
        score = 0
        if query_lower and query_lower in positive:
            score += 8
        for term in terms:
            if not term:
                continue
            if term in name:
                score += 6
            if term in tags or term == manifest.category.lower():
                score += 4
            if term in positive:
                score += 1
        return score
