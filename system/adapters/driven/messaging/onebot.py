#!/usr/bin/env python3
# Inari · OneBot v11 消息发送适配器
# 文件：system/adapters/driven/messaging/onebot.py
# 版本：随 Inari 仓库统一管理
# 依赖：core.utils.text, logging, nonebot, ports.memory, typing
# 联动：被 composition.runtime, tests.unit.test_admin_runtime 导入
# 层级：Adapter — Driven / messaging
"""OneBot v11 消息发送适配器。"""

from __future__ import annotations

import logging
from typing import Callable

from core.utils.text import split_reply_text
from ports.memory import MemoryScope

logger = logging.getLogger(__name__)


# ============================================================================
# 1. 主要实现
# ============================================================================
class OneBotMessenger:
    """OneBotMessenger：OneBot v11 消息发送适配器。"""
    def __init__(self, bots_provider: Callable[[], dict] | None = None) -> None:
        """初始化实例。"""
        self._bots_provider = bots_provider

    async def send_to_scope(self, scope: str, text: str) -> bool:
        """send_to_scope：实现OneBot v11 消息发送适配器对应逻辑。

        Args:
            scope: 记忆作用域。（str）
            text: 文本内容。（str）

        Returns:
            bool。
        """
        try:
            parsed = MemoryScope.parse(scope)
            target_id = int(parsed.id)
        except (ValueError, TypeError):
            return False
        if self._bots_provider is None:
            import nonebot

            bots = nonebot.get_bots()
        else:
            bots = self._bots_provider()
        if not bots:
            return False
        for bot in bots.values():
            try:
                for chunk in split_reply_text(text):
                    params: dict[str, object] = {
                        "message_type": parsed.type,
                        "message": chunk,
                    }
                    if parsed.type == "group":
                        params["group_id"] = target_id
                    else:
                        params["user_id"] = target_id
                    await bot.call_api("send_msg", **params)
                return True
            except Exception as exc:  # noqa: BLE001
                logger.warning("OneBot scope delivery failed: %s", type(exc).__name__)
        return False
