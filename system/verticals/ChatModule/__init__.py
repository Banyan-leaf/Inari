#!/usr/bin/env python3
# Inari · Inari 对话场景垂直模块
# 文件：system/verticals/ChatModule/__init__.py
# 版本：随 Inari 仓库统一管理
# 依赖：verticals.ChatModule.service
# 联动：被 composition.bootstrap, tests.unit.test_chat_module 导入
# 层级：L3 — 应用场景
"""Inari 对话场景垂直模块。"""
from verticals.ChatModule.service import ChatModule

__all__ = ["ChatModule"]
