#!/usr/bin/env python3
# Inari · Neo4j 连接配置；密码字段不进 repr
# 文件：system/shared/neo4j_settings.py
# 版本：随 Inari 仓库统一管理
# 依赖：dataclasses, os
# 联动：被 adapters.driven.graph.neo4j_graph, composition.bootstrap, composition.runtime, scripts.backfill_graph, scripts.eval_m4, scripts.rebuild_graph_projection 等 导入
# 层级：Shared — 配置与公共设施
"""Neo4j 连接配置；密码字段不进 repr。"""

from __future__ import annotations

from dataclasses import dataclass, field
import os


# ============================================================================
# 1. 主要实现
# ============================================================================
@dataclass(frozen=True, slots=True)
class Neo4jSettings:
    """Neo4jSettings：Neo4j 连接配置；密码字段不进 repr。"""
    uri: str
    user: str
    password: str = field(repr=False)

    @classmethod
    def from_env(cls) -> "Neo4jSettings | None":
        """from_env：实现Neo4j 连接配置；密码字段不进 repr对应逻辑。

        Returns:
            'Neo4jSettings | None'。
        """
        password = os.getenv("NEO4J_PASSWORD", "").strip()
        if not password:
            return None
        uri = os.getenv("NEO4J_URI", "bolt://neo4j:7687").strip() or "bolt://neo4j:7687"
        user = os.getenv("NEO4J_USER", "neo4j").strip() or "neo4j"
        return cls(uri=uri, user=user, password=password)
