#!/usr/bin/env python3
# Inari · test_scheduler
# 文件：system/tests/unit/test_scheduler.py
# 版本：随 Inari 仓库统一管理
# 依赖：asyncio, os, shared.interaction_settings, units.SchedulerUnit.service, unittest, unittest.mock
# 联动：无直接导入方
# 层级：Test — 单元/集成测试

"""测试模块：system/tests/unit/test_scheduler.py。"""
from __future__ import annotations

import asyncio
import os
import unittest
from unittest.mock import patch

from units.SchedulerUnit.service import ChatScheduler
from shared.interaction_settings import InteractionSettings


# ============================================================================
# 1. 主要实现
# ============================================================================
class ChatSchedulerTest(unittest.IsolatedAsyncioTestCase):
    """ChatSchedulerTest：测试用例集合。"""
    async def test_group_debounce_keeps_only_last_action(self) -> None:
        """测试用例：test_group_debounce_keeps_only_last_action。"""
        executed = []

        def action(name: str):
            async def run() -> None:
                executed.append(name)

            return run

        scheduler = ChatScheduler(debounce_seconds=0.05, cooldown_seconds=0)
        try:
            first = asyncio.create_task(
                scheduler.run(action("first"), scope="group:1", user_id="u1", is_group=True)
            )
            await asyncio.sleep(0.01)
            second = asyncio.create_task(
                scheduler.run(action("second"), scope="group:1", user_id="u1", is_group=True)
            )
            self.assertIsNone(await first)
            await second
        finally:
            await scheduler.close()
        self.assertEqual(executed, ["second"])

    async def test_user_cooldown_blocks_repeat_action(self) -> None:
        """测试用例：test_user_cooldown_blocks_repeat_action。"""
        executed = []

        def action(name: str):
            async def run() -> None:
                executed.append(name)

            return run

        scheduler = ChatScheduler(debounce_seconds=0, cooldown_seconds=0.2)
        try:
            await scheduler.run(action("first"), scope="private:1", user_id="u1", is_group=False)
            self.assertIsNone(
                await scheduler.run(action("second"), scope="private:1", user_id="u1", is_group=False)
            )
            self.assertEqual(executed, ["first"])
            await asyncio.sleep(0.2)
            await scheduler.run(action("third"), scope="private:1", user_id="u1", is_group=False)
        finally:
            await scheduler.close()
        self.assertEqual(executed, ["first", "third"])

    async def test_single_group_is_serialized(self) -> None:
        """测试用例：test_single_group_is_serialized。"""
        active = 0
        max_active = 0
        executed = []

        def action(name: str, delay: float):
            async def run() -> None:
                nonlocal active, max_active
                active += 1
                max_active = max(max_active, active)
                await asyncio.sleep(delay)
                executed.append(name)
                active -= 1

            return run

        scheduler = ChatScheduler(
            debounce_seconds=0,
            cooldown_seconds=0,
            group_serialize=True,
        )
        try:
            await asyncio.gather(
                scheduler.run(action("a", 0.05), scope="group:1", user_id="u1", is_group=True),
                scheduler.run(action("b", 0.05), scope="group:1", user_id="u2", is_group=True),
            )
        finally:
            await scheduler.close()
        self.assertEqual(max_active, 1)
        self.assertEqual(set(executed), {"a", "b"})

    async def test_action_failure_is_not_reported_as_throttling(self) -> None:
        """业务异常继续向调用方传播；只有 debounce/cooldown 返回 None。"""

        async def fail() -> str:
            raise RuntimeError("boom")

        scheduler = ChatScheduler(debounce_seconds=0, cooldown_seconds=0)
        try:
            with self.assertRaisesRegex(RuntimeError, "boom"):
                await scheduler.run(
                    fail,
                    scope="private:1",
                    user_id="u1",
                    is_group=False,
                )
        finally:
            await scheduler.close()

    def test_interaction_settings_from_env(self) -> None:
        """测试用例：test_interaction_settings_from_env。"""
        with patch.dict(
            os.environ,
            {
                "CHAT_DEBOUNCE_SECONDS": "0.5",
                "CHAT_COOLDOWN_SECONDS": "3",
                "CHAT_GROUP_SERIALIZE": "false",
            },
            clear=False,
        ):
            settings = InteractionSettings.from_env()
        self.assertEqual(settings.debounce_seconds, 0.5)
        self.assertEqual(settings.cooldown_seconds, 3.0)
        self.assertFalse(settings.group_serialize)


if __name__ == "__main__":
    unittest.main()
