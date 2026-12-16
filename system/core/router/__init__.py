#!/usr/bin/env python3
# Inari · 协议无关的命令/触发路由层（DawnSys 对齐）
# 文件：system/core/router/__init__.py
# 版本：随 Inari 仓库统一管理
# 依赖：core.router.models, core.router.router
# 联动：被 adapters.driving.onebot.addressing, adapters.driving.onebot.handlers, core.router.router, tests.unit.test_architecture, tests.unit.test_router 导入
# 层级：L1 — 协议无关内核
"""协议无关的命令/触发路由层（DawnSys 对齐）。"""
from core.router.models import InboundRoute, RouteDecision
from core.router.router import Router

__all__ = ["InboundRoute", "RouteDecision", "Router"]
