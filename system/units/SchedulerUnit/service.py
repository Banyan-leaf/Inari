"""调度单元：同用户防抖、用户冷却、单群串行与并发控制。"""

from __future__ import annotations

import asyncio
import logging
import time

from ports.scheduler import ChatAction

logger = logging.getLogger(__name__)


class ChatScheduler:
    def __init__(
        self,
        *,
        debounce_seconds: float = 1.5,
        cooldown_seconds: float = 10.0,
        group_serialize: bool = True,
    ) -> None:
        if debounce_seconds < 0 or cooldown_seconds < 0:
            raise ValueError("debounce and cooldown must be >= 0")
        self._debounce_seconds = debounce_seconds
        self._cooldown_seconds = cooldown_seconds
        self._group_serialize = group_serialize
        self._pending: dict[str, asyncio.Task[None]] = {}
        self._last_run: dict[str, float] = {}
        self._locks: dict[str, asyncio.Lock] = {}
        self._tasks: set[asyncio.Task[None]] = set()

    def submit(
        self,
        action: ChatAction,
        *,
        scope: str,
        user_id: str,
        is_group: bool,
    ) -> None:
        if is_group and self._debounce_seconds > 0:
            key = f"{scope}:{user_id}"
            previous = self._pending.pop(key, None)
            if previous is not None and not previous.done():
                previous.cancel()
            task = self._spawn(self._debounced(key, scope, user_id, action))
            self._pending[key] = task
            return
        self._spawn(self._execute(scope, user_id, action, is_group=is_group))

    def _spawn(self, coro) -> asyncio.Task[None]:
        task = asyncio.create_task(coro)
        self._tasks.add(task)
        task.add_done_callback(self._tasks.discard)
        return task

    async def _debounced(
        self,
        key: str,
        scope: str,
        user_id: str,
        action: ChatAction,
    ) -> None:
        try:
            await asyncio.sleep(self._debounce_seconds)
        except asyncio.CancelledError:
            return
        if self._pending.get(key) is asyncio.current_task():
            self._pending.pop(key, None)
        await self._execute(scope, user_id, action, is_group=True)

    async def _execute(
        self,
        scope: str,
        user_id: str,
        action: ChatAction,
        *,
        is_group: bool,
    ) -> None:
        now = time.monotonic()
        if self._cooldown_seconds > 0:
            last = self._last_run.get(user_id)
            if last is not None and now - last < self._cooldown_seconds:
                return
            self._last_run[user_id] = now

        try:
            if is_group and self._group_serialize:
                lock = self._locks.setdefault(scope, asyncio.Lock())
                async with lock:
                    await action()
            else:
                await action()
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001 - one failed reply must not kill scheduler
            logger.warning("scheduled chat action failed: %s", type(exc).__name__)

    async def close(self) -> None:
        tasks = list(self._tasks)
        for task in tasks:
            task.cancel()
        if tasks:
            await asyncio.gather(*tasks, return_exceptions=True)
        self._tasks.clear()
        self._pending.clear()
