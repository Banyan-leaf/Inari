from __future__ import annotations

import unittest

from ports.chat import ChatRequest
from verticals.ChatModule.service import ChatModule


class FakeResponder:
    def __init__(self) -> None:
        self.requests = []

    async def respond(self, request):
        self.requests.append(request)
        return "回复"


class FakeScheduler:
    def __init__(self) -> None:
        self.submissions = []

    def submit(self, action, *, scope, user_id, is_group):
        self.submissions.append((action, scope, user_id, is_group))

    async def close(self):
        return None


class ChatModuleTest(unittest.IsolatedAsyncioTestCase):
    async def test_submit_runs_responder_and_delivers_reply(self) -> None:
        responder = FakeResponder()
        scheduler = FakeScheduler()
        delivered = []
        request = ChatRequest(scope="group:1", user_id="u1", text="你好")

        async def deliver(text: str) -> None:
            delivered.append(text)

        module = ChatModule(responder=responder, scheduler=scheduler)
        module.submit(request, deliver, is_group=True)
        self.assertEqual(responder.requests, [])
        self.assertEqual(scheduler.submissions[0][1:], ("group:1", "u1", True))
        await scheduler.submissions[0][0]()
        self.assertEqual(responder.requests, [request])
        self.assertEqual(delivered, ["回复"])


class PortCompatibilityTest(unittest.TestCase):
    def test_db_ports_re_export_same_types(self) -> None:
        from ports.admin import AdminService as TopAdmin
        from ports.db.admin import AdminService as DbAdmin
        from ports.db.memory import MemoryScope as DbScope
        from ports.db.tools import ToolApproval as DbApproval
        from ports.memory import MemoryScope as TopScope
        from ports.tools import ToolApproval as TopApproval

        self.assertIs(TopScope, DbScope)
        self.assertIs(TopApproval, DbApproval)
        self.assertIs(TopAdmin, DbAdmin)


if __name__ == "__main__":
    unittest.main()
