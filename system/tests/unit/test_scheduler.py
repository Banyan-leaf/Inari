from __future__ import annotations

import asyncio
import os
import unittest
from unittest.mock import patch

from units.SchedulerUnit.service import ChatScheduler
from shared.interaction_settings import InteractionSettings


class ChatSchedulerTest(unittest.IsolatedAsyncioTestCase):
    async def test_group_debounce_keeps_only_last_action(self) -> None:
        executed = []

        def action(name: str):
            async def run() -> None:
                executed.append(name)

            return run

        scheduler = ChatScheduler(debounce_seconds=0.05, cooldown_seconds=0)
        try:
            scheduler.submit(action("first"), scope="group:1", user_id="u1", is_group=True)
            await asyncio.sleep(0.01)
            scheduler.submit(action("second"), scope="group:1", user_id="u1", is_group=True)
            await asyncio.sleep(0.12)
        finally:
            await scheduler.close()
        self.assertEqual(executed, ["second"])

    async def test_user_cooldown_blocks_repeat_action(self) -> None:
        executed = []

        def action(name: str):
            async def run() -> None:
                executed.append(name)

            return run

        scheduler = ChatScheduler(debounce_seconds=0, cooldown_seconds=0.2)
        try:
            scheduler.submit(action("first"), scope="private:1", user_id="u1", is_group=False)
            await asyncio.sleep(0.03)
            scheduler.submit(action("second"), scope="private:1", user_id="u1", is_group=False)
            await asyncio.sleep(0.05)
            self.assertEqual(executed, ["first"])
            await asyncio.sleep(0.2)
            scheduler.submit(action("third"), scope="private:1", user_id="u1", is_group=False)
            await asyncio.sleep(0.03)
        finally:
            await scheduler.close()
        self.assertEqual(executed, ["first", "third"])

    async def test_single_group_is_serialized(self) -> None:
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
            scheduler.submit(action("a", 0.05), scope="group:1", user_id="u1", is_group=True)
            scheduler.submit(action("b", 0.05), scope="group:1", user_id="u2", is_group=True)
            await asyncio.sleep(0.16)
        finally:
            await scheduler.close()
        self.assertEqual(max_active, 1)
        self.assertEqual(set(executed), {"a", "b"})

    def test_interaction_settings_from_env(self) -> None:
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
