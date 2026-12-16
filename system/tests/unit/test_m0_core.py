import asyncio
import unittest

from adapters.driving.onebot.addressing import RecentSentMessages
from ports.chat import ChatRequest
from units.ChatUnit.service import PlaceholderChatService


class RecentSentMessagesTest(unittest.TestCase):
    def test_contains_and_eviction(self) -> None:
        tracker = RecentSentMessages(maxlen=2)
        tracker.add(10)
        tracker.add(11)
        tracker.add(10)  # 重复不挤掉 11
        self.assertIn(10, tracker)
        self.assertIn(11, tracker)
        tracker.add(12)
        self.assertNotIn(10, tracker)
        self.assertIn(11, tracker)
        self.assertIn(12, tracker)


class PlaceholderChatServiceTest(unittest.TestCase):
    def test_returns_configured_reply(self) -> None:
        service = PlaceholderChatService("占位回复")
        request = ChatRequest(scope="group:1", user_id="2", text="你好")
        result = asyncio.run(service.respond(request))
        self.assertEqual(result, "占位回复")


if __name__ == "__main__":
    unittest.main()
