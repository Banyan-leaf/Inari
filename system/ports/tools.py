#!/usr/bin/env python3
# Inari · 兼容层：数据库端口定义已迁移到 ports.db.tools
# 文件：system/ports/tools.py
# 版本：随 Inari 仓库统一管理
# 依赖：ports.db.tools
# 联动：被 adapters.driven.persistence.postgres_tools, adapters.driving.onebot.handlers, composition.runtime, core.tool_calling.runner, tests.integration.test_tools_postgres 等 导入
# 层级：L0 — Ports
"""兼容层：数据库端口定义已迁移到 ports.db.tools。"""
from ports.db.tools import *  # noqa: F401,F403
