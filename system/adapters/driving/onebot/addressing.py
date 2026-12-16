"""群聊触发规则辅助：@机器人、回复机器人消息、私聊直达。"""

from __future__ import annotations

from collections import deque

from nonebot.adapters.onebot.v11 import (
    GroupMessageEvent,
    MessageEvent,
)

from core.router.models import InboundRoute


class RecentSentMessages:
    """保存机器人近期发出的消息 ID，用于识别“引用/回复机器人消息”。

    M0 只在内存中保留有限窗口；重启后历史引用不再触发。后续由持久化会话层接管。
    """

    def __init__(self, maxlen: int = 1000) -> None:
        if maxlen <= 0:
            raise ValueError("maxlen must be positive")
        self._ids: deque[int] = deque(maxlen=maxlen)
        self._id_set: set[int] = set()

    def add(self, message_id: int) -> None:
        if message_id in self._id_set:
            return
        if len(self._ids) == self._ids.maxlen:
            oldest = self._ids.popleft()
            self._id_set.discard(oldest)
        self._ids.append(message_id)
        self._id_set.add(message_id)

    def __contains__(self, message_id: int) -> bool:
        return message_id in self._id_set


def _reply_target_id(event: MessageEvent) -> int | None:
    for segment in event.message:
        if segment.type != "reply":
            continue
        try:
            return int(segment.data.get("id"))
        except (TypeError, ValueError):
            return None
    return None


def scope_for_event(event: MessageEvent) -> str:
    return (
        f"group:{event.group_id}"
        if isinstance(event, GroupMessageEvent)
        else f"private:{event.user_id}"
    )


def build_inbound_route(
    event: MessageEvent,
    sent_messages: RecentSentMessages,
    *,
    is_admin: bool = False,
) -> InboundRoute:
    """把 OneBot 事件翻译为协议无关的路由输入。"""

    is_group = isinstance(event, GroupMessageEvent)
    mentioned_bot = bool(event.is_tome()) if is_group else False
    reply_to_bot = False
    if is_group:
        # 某些 OneBot 实现会在事件里带 reply 详情；带的话直接比对发送者。
        reply = getattr(event, "reply", None)
        if reply is not None:
            sender = getattr(reply, "sender", None)
            if getattr(sender, "user_id", None) == event.self_id:
                reply_to_bot = True
        if not reply_to_bot:
            # 通用兜底：NapCat 默认只给 reply 段的 message_id，比对机器人已发消息缓存。
            reply_id = _reply_target_id(event)
            reply_to_bot = reply_id is not None and reply_id in sent_messages
    return InboundRoute(
        scope=scope_for_event(event),
        user_id=str(event.user_id),
        text=event.get_plaintext().strip(),
        is_admin=is_admin,
        is_group=is_group,
        mentioned_bot=mentioned_bot,
        reply_to_bot=reply_to_bot,
        from_self=event.user_id == event.self_id,
    )
