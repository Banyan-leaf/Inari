#!/usr/bin/env python3
# Inari · 回调消息发送适配器：把跨作用域主动消息交给框架注入的发送函数
# 文件：system/adapters/driven/messaging/callback.py
# 版本：随 Inari 仓库统一管理
# 依赖：core.utils.text, ports.memory, typing
# 联动：被 composition.runtime 导入
# 层级：Adapter — Driven / messaging
"""回调消息发送适配器：协议细节由接入层（AstrBot 插件）提供。"""

from __future__ import annotations

from collections.abc import Awaitable, Callable

from core.utils.text import split_reply_text

ScopeSender = Callable[[str, str], Awaitable[bool]]


class CallbackMessenger:
    """按块调用回调发送函数，返回是否全部发送成功。"""

    def __init__(self, sender: ScopeSender | None = None) -> None:
        self._sender = sender

    async def send_to_scope(self, scope: str, text: str) -> bool:
        """send_to_scope：calls sender(scope, chunk) for each chunk."""

        if self._sender is None:
            return False
        chunks = split_reply_text(text)
        if not chunks:
            return False
        for chunk in chunks:
            try:
                delivered = await self._sender(scope, chunk)
            except Exception:  # noqa: BLE001 - delivery failure must not crash caller
                return False
            if not delivered:
                return False
        return True


class NullMessenger:
    """未接入任何发送通道时使用；始终返回未送达。"""

    async def send_to_scope(self, scope: str, text: str) -> bool:
        return False
