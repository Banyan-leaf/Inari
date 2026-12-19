#!/usr/bin/env python3
# Inari · 平台触发辅助：机器人已发消息 ID 缓存与作用域解析
# 文件：system/adapters/driving/triggers.py
# 版本：随 Inari 仓库统一管理
# 依赖：collections, ports.memory
# 联动：被接入层与测试导入
# 层级：Adapter — Driving
"""平台触发辅助：不依赖具体机器人框架。"""

from __future__ import annotations

from collections import deque


class RecentSentMessages:
    """保存机器人近期发出的消息 ID，用于识别“引用/回复机器人消息”。"""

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

