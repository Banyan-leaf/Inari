#!/usr/bin/env python3
# Inari · 兼容层：数据库端口定义已迁移到 ports.db.graph
# 文件：system/ports/graph.py
# 版本：随 Inari 仓库统一管理
# 依赖：ports.db.graph
# 联动：被 adapters.driven.graph.neo4j_graph, adapters.driven.persistence.postgres_graph, core.context.graph_builder, core.context.pipeline, tests.integration.test_graph_flow 等 导入
# 层级：L0 — Ports
"""兼容层：数据库端口定义已迁移到 ports.db.graph。"""
from ports.db.graph import *  # noqa: F401,F403
