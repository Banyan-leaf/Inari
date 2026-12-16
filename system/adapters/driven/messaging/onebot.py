"""OneBot v11 消息发送适配器。"""

from __future__ import annotations

import logging
from typing import Callable

from core.utils.text import split_reply_text
from ports.memory import MemoryScope

logger = logging.getLogger(__name__)


class OneBotMessenger:
    def __init__(self, bots_provider: Callable[[], dict] | None = None) -> None:
        self._bots_provider = bots_provider

    async def send_to_scope(self, scope: str, text: str) -> bool:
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
