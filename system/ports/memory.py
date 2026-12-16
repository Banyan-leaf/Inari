#!/usr/bin/env python3
# Inari · 兼容层：数据库端口定义已迁移到 ports.db.memory
# 文件：system/ports/memory.py
# 版本：随 Inari 仓库统一管理
# 依赖：ports.db.memory
# 联动：被 adapters.driven.graph.neo4j_graph, adapters.driven.messaging.onebot, adapters.driven.persistence.postgres_graph, adapters.driven.persistence.postgres_memory 等 导入
# 层级：L0 — Ports
"""兼容层：数据库端口定义已迁移到 ports.db.memory。"""
from ports.db.memory import *  # noqa: F401,F403
