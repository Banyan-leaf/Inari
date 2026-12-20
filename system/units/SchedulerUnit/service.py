#!/usr/bin/env python3
# Inari · 调度单元：同用户防抖、用户冷却、单群串行与并发控制
# 文件：system/units/SchedulerUnit/service.py
# 版本：随 Inari 仓库统一管理
# 依赖：asyncio, logging, ports.scheduler, time
# 联动：被 composition.bootstrap, tests.unit.test_scheduler 导入
# 层级：L2 — 业务单元
"""调度单元：同用户防抖、用户冷却、单群串行与并发控制。"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Coroutine
from typing import Any, TypeVar

from ports.scheduler import ChatAction

ResultT = TypeVar("ResultT")
SpawnT = TypeVar("SpawnT")


# ============================================================================
# 1. 主要实现
# ============================================================================
class ChatScheduler:
    """ChatScheduler：调度单元：同用户防抖、用户冷却、单群串行与并发控制。"""
    def __init__(
        self,
        *,
        debounce_seconds: float = 1.5,
        cooldown_seconds: float = 10.0,
        group_serialize: bool = True,
    ) -> None:
        """初始化实例。"""
        if debounce_seconds < 0 or cooldown_seconds < 0:
            raise ValueError("debounce and cooldown must be >= 0")
        self._debounce_seconds = debounce_seconds
        self._cooldown_seconds = cooldown_seconds
        self._group_serialize = group_serialize
        self._pending: dict[str, asyncio.Task[Any]] = {}
        self._last_run: dict[str, float] = {}
        self._locks: dict[str, asyncio.Lock] = {}
        self._tasks: set[asyncio.Task[Any]] = set()

    async def run(
        self,
        action: ChatAction[ResultT],
        *,
        scope: str,
        user_id: str,
        is_group: bool,
    ) -> ResultT | None:
        """等待一次调度完成；被后续消息替换或处于冷却期时返回 None。"""
        if is_group and self._debounce_seconds > 0:
            key = f"{scope}:{user_id}"
            previous = self._pending.pop(key, None)
            if previous is not None and not previous.done():
                previous.cancel()
            task = self._spawn(
                self._debounced(key, scope, user_id, action)
            )
            self._pending[key] = task
            try:
                return await task
            except asyncio.CancelledError:
                return None
            finally:
                if self._pending.get(key) is task:
                    self._pending.pop(key, None)
        return await self._execute(scope, user_id, action, is_group=is_group)

    def submit(
        self,
        action: ChatAction[Any],
        *,
        scope: str,
        user_id: str,
        is_group: bool,
    ) -> None:
        """兼容旧调用方：后台提交任务；新代码应使用可等待的 run。

        Args:
            action: 参数。（ChatAction）
            scope: 记忆作用域。（str）
            user_id: QQ 用户 ID。（str）
            is_group: 参数。（bool）

        Returns:
            None。
        """
        self._spawn(
            self.run(action, scope=scope, user_id=user_id, is_group=is_group)
        )

    def _spawn(
        self, coro: Coroutine[Any, Any, SpawnT]
    ) -> asyncio.Task[SpawnT]:
        """_spawn：调度单元：同用户防抖、用户冷却、单群串行与并发控制的内部辅助操作。

        Args:
            coro: 参数。

        Returns:
            asyncio.Task[None]。
        """
        task = asyncio.create_task(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return task

    async def _debounced(
        self,
        key: str,
        scope: str,
        user_id: str,
        action: ChatAction[ResultT],
    ) -> ResultT | None:
        """_debounced：调度单元：同用户防抖、用户冷却、单群串行与并发控制的内部辅助操作。

        Args:
            key: 参数。（str）
            scope: 记忆作用域。（str）
            user_id: QQ 用户 ID。（str）
            action: 参数。（ChatAction）

        Returns:
            None。
        """
        try:
            await asyncio.sleep(self._debounce_seconds)
        except asyncio.CancelledError:
            return None
        return await self._execute(scope, user_id, action, is_group=True)

    async def _execute(
        self,
        scope: str,
        user_id: str,
        action: ChatAction[ResultT],
        *,
        is_group: bool,
    ) -> ResultT | None:
        """_execute：调度单元：同用户防抖、用户冷却、单群串行与并发控制的内部辅助操作。

        Args:
            scope: 记忆作用域。（str）
            user_id: QQ 用户 ID。（str）
            action: 参数。（ChatAction）
            is_group: 参数。（bool）

        Returns:
            None。
        """
        now = time.monotonic()
        if self._cooldown_seconds > 0:
            last = self._last_run.get(user_id)
            if last is not None and now - last < self._cooldown_seconds:
                return None
            self._last_run[user_id] = now

        if is_group and self._group_serialize:
            lock = self._locks.setdefault(scope, asyncio.Lock())
            async with lock:
                return await action()
        return await action()

    async def close(self) -> None:
        """close：实现调度单元：同用户防抖、用户冷却、单群串行与并发控制对应逻辑。

        Returns:
            None。
        """
        tasks = list(self._tasks)
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        self._tasks.clear()
        self._pending.clear()
