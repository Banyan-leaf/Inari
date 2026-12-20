"""Tests for the protocol-independent command scenario."""

from __future__ import annotations

import unittest

from core.router.models import InboundRoute, RouteDecision
from ports.chat import ChatRequest
from ports.tools import ToolApprovalDecision
from verticals.CommandScenario.service import CommandScenarioService


class _MemoryAdmin:
    async def show_memories(self, request):
        return f"memories:{request.scope}:{request.user_id}"

    async def forget_me(self, request):
        return "forgot-me"

    async def forget_scope(self, request):
        return "forgot-scope"

    async def remember(self, request, text):
        return f"remembered:{text}"

    async def forget_matching(self, request, query):
        return f"forgot:{query}"

    async def correct(self, request, memory_ref, new_content):
        return f"corrected:{memory_ref}:{new_content}"


class _Responder:
    def __init__(self) -> None:
        self.requests: list[ChatRequest] = []

    async def respond(self, request: ChatRequest) -> str:
        self.requests.append(request)
        return "resumed"


class _ToolAdmin:
    async def approve_tool_with_resume(self, approval_id, admin_user_id, confirmation_code=None):
        return ToolApprovalDecision(
            reply=f"approved:{approval_id}:{confirmation_code}",
            resume_request=ChatRequest(scope="group:9", user_id="u2", text="resume"),
        )

    async def deny_tool(self, approval_id, admin_user_id):
        return f"denied:{approval_id}"

    async def list_all_approvals(self):
        return "approvals"


class CommandScenarioTest(unittest.IsolatedAsyncioTestCase):
    def setUp(self) -> None:
        self.route = InboundRoute(
            scope="group:9",
            user_id="u1",
            text="",
            is_group=True,
            is_admin=True,
        )

    async def test_memory_commands_are_executed_by_scenario(self) -> None:
        scenario = CommandScenarioService(memory_admin=_MemoryAdmin(), responder=_Responder())

        self.assertEqual(
            await scenario.dispatch(
                RouteDecision(kind="memory", command="remember", arguments=("喜欢", "咖啡")),
                self.route,
            ),
            ["remembered:喜欢 咖啡"],
        )
        self.assertEqual(
            await scenario.dispatch(
                RouteDecision(kind="memory", command="forget_all"),
                self.route,
            ),
            ["forgot-scope"],
        )
        self.assertEqual(
            await scenario.dispatch(
                RouteDecision(kind="memory", command="correct", arguments=("abc",)),
                self.route,
            ),
            ["用法：/correct <记忆ID前8位> <新内容>"],
        )

    async def test_approval_resume_is_sent_to_original_scope(self) -> None:
        responder = _Responder()
        sent: list[tuple[str, str]] = []

        async def send_to_scope(scope: str, text: str) -> bool:
            sent.append((scope, text))
            return True

        scenario = CommandScenarioService(
            responder=responder,
            tool_admin=_ToolAdmin(),
            send_to_scope=send_to_scope,
        )
        replies = await scenario.dispatch(
            RouteDecision(kind="approval", command="approve", arguments=("a1", "c1")),
            self.route,
        )

        self.assertEqual(replies, ["approved:a1:c1"])
        self.assertEqual(sent, [("group:9", "resumed")])
        self.assertEqual(len(responder.requests), 1)

    async def test_help_and_missing_arguments_keep_legacy_text(self) -> None:
        scenario = CommandScenarioService(responder=_Responder())
        help_reply = await scenario.dispatch(
            RouteDecision(kind="command", command="help"), self.route
        )
        self.assertIn("/ping 检查连通性", help_reply[0])
        self.assertEqual(
            await scenario.dispatch(
                RouteDecision(kind="approval", command="approve"), self.route
            ),
            ["用法：/approve <审批编号> [确认码]"],
        )


if __name__ == "__main__":
    unittest.main()
