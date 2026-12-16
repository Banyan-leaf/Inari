#!/usr/bin/env python3
# Inari · 消息发送端口
# 文件：system/ports/messaging.py
# 版本：随 Inari 仓库统一管理
# 依赖：typing
# 联动：无直接导入方
# 层级：L0 — Ports
"""消息发送端口。"""

from __future__ import annotations

from typing import Protocol


# ============================================================================
# 1. 主要实现
# ============================================================================
class Messaging(Protocol):
    """Messaging：消息发送端口的端口/协议接口。"""
    async def send_to_scope(self, scope: str, text: str) -> bool: ...
