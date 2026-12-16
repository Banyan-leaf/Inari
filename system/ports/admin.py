#!/usr/bin/env python3
# Inari · 兼容层：数据库端口定义已迁移到 ports.db.admin
# 文件：system/ports/admin.py
# 版本：随 Inari 仓库统一管理
# 依赖：ports.db.admin
# 联动：被 adapters.driving.http.admin, tests.unit.test_chat_module 导入
# 层级：L0 — Ports
"""兼容层：数据库端口定义已迁移到 ports.db.admin。"""
from ports.db.admin import *  # noqa: F401,F403
