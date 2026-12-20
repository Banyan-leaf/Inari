#!/usr/bin/env python3
"""生产组合根与消息分发的对象图测试。"""

from __future__ import annotations

import unittest
from unittest.mock import patch

from adapters.driving.message_dispatcher import MessageDispatcher
from composition.bootstrap import build_application
from core.router.models import InboundRoute
from shared.settings import M0Settings
from units.SchedulerUnit.service import ChatScheduler
from verticals.ChatModule.service import ChatModule


class RecordingScenario:
    def __init__(self, reply: str | None = "scheduled") -> None:
        self.reply = reply
        self.calls = []

    async def respond(self, request, *, is_group: bool):
        self.calls.append((request, is_group))
        return self.reply


class FailingResponder:
    async def respond(self, request):
        raise AssertionError("dispatcher bypassed ChatScenario")


class RecordingCommandScenario:
    def __init__(self) -> None:
        self.calls = []

    async def dispatch(self, decision, route):
        self.calls.append((decision, route))
        return ["command-result"]


class CompositionTest(unittest.IsolatedAsyncioTestCase):
    async def test_build_application_wires_chat_scenario_and_scheduler(self) -> None:
        with patch.dict(
            "os.environ",
            {
                "POSTGRES_PASSWORD": "test-only",
                "DEEPSEEK_API_KEY": "",
                "EMBEDDING_BASE_URL": "",
                "EMBEDDING_API_KEY": "",
                "EMBEDDING_MODEL": "",
                "EMBEDDING_DIM": "",
                "NEO4J_PASSWORD": "",
                "PERSONA_ID": "",
                "MCP_SERVERS_JSON": "",
                "MCP_SERVERS_FILE": "",
                "CHAT_DEBOUNCE_SECONDS": "0.25",
                "CHAT_COOLDOWN_SECONDS": "2",
                "CHAT_GROUP_SERIALIZE": "true",
            },
            clear=True,
        ):
            application = build_application()
        self.assertIsInstance(application.scheduler, ChatScheduler)
        self.assertIsInstance(application.chat_scenario, ChatModule)
        self.assertIs(application.chat_scenario._responder, application.runtime)
        self.assertIs(application.chat_scenario._scheduler, application.scheduler)
        await application.stop()

    async def test_dispatcher_routes_chat_through_scenario(self) -> None:
        scenario = RecordingScenario()
        dispatcher = MessageDispatcher(
            FailingResponder(),
            M0Settings(chat_reply="fallback", command_prefixes=("/",)),
            chat_module=scenario,
        )
        route = InboundRoute(
            scope="group:1",
            user_id="u1",
            text="hello",
            is_group=True,
            mentioned_bot=True,
        )
        replies = await dispatcher.handle(route)
        self.assertEqual(replies, ["scheduled"])
        self.assertEqual(len(scenario.calls), 1)
        self.assertTrue(scenario.calls[0][1])

    async def test_dispatcher_returns_no_reply_when_scheduler_drops_request(self) -> None:
        scenario = RecordingScenario(reply=None)
        dispatcher = MessageDispatcher(
            FailingResponder(),
            M0Settings(chat_reply="fallback", command_prefixes=("/",)),
            chat_module=scenario,
        )
        route = InboundRoute(
            scope="private:u1", user_id="u1", text="hello", is_group=False
        )
        self.assertEqual(await dispatcher.handle(route), [])

    async def test_dispatcher_delegates_command_to_command_scenario(self) -> None:
        command_scenario = RecordingCommandScenario()
        dispatcher = MessageDispatcher(
            FailingResponder(),
            M0Settings(chat_reply="fallback", command_prefixes=("/",)),
            command_scenario=command_scenario,
        )
        route = InboundRoute(scope="private:u1", user_id="u1", text="/ping")

        self.assertEqual(await dispatcher.handle(route), ["command-result"])
        self.assertEqual(len(command_scenario.calls), 1)
        self.assertEqual(command_scenario.calls[0][0].command, "ping")


if __name__ == "__main__":
    unittest.main()
