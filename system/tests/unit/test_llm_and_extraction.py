from __future__ import annotations

import json
import unittest
from datetime import datetime, timezone
from uuid import uuid4

import httpx

from adapters.driven.ai.deepseek import DeepSeekClient
from adapters.driving.onebot.handlers import split_reply_text
from ports.llm import LlmError, LlmMessage, LlmResponse, LlmToolCall, LlmToolSpec
from ports.memory import MemoryRecord, MemoryScope, StoredMessage
from shared.llm_settings import DeepSeekSettings
from units.MemoryUnit.extraction import MemoryExtractor, is_explicit_remember
from units.MemoryUnit.query_rewrite import QueryRewriter


class FakeLlm:
    def __init__(self, responses):
        self.responses = list(responses)
        self.calls = []

    async def chat(self, messages, **kwargs):
        self.calls.append((list(messages), kwargs))
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response

    async def aclose(self) -> None:
        return None


def _response(text: str, reasoning_content: str | None = None) -> LlmResponse:
    return LlmResponse(
        text=text,
        model="fake",
        prompt_tokens=1,
        completion_tokens=1,
        total_tokens=2,
        finish_reason="stop",
        reasoning_content=reasoning_content,
    )


def _memory_record(content: str) -> MemoryRecord:
    now = datetime.now(timezone.utc)
    return MemoryRecord(
        id=uuid4(),
        scope=MemoryScope("group", "1"),
        subject_user_id="123",
        kind="fact",
        content=content,
        importance=0.5,
        confidence=0.8,
        source_message_ids=(),
        valid_from=now,
        valid_to=None,
        is_active=True,
        metadata={},
        embedding_model=None,
        embedding_dim=None,
        created_at=now,
        updated_at=now,
    )


class DeepSeekClientTest(unittest.IsolatedAsyncioTestCase):
    async def test_payload_enables_low_thinking_and_selects_model(self) -> None:
        seen = {}

        def handler(request: httpx.Request) -> httpx.Response:
            seen["path"] = request.url.path
            seen["auth"] = request.headers.get("authorization")
            seen["payload"] = json.loads(request.content)
            return httpx.Response(
                200,
                json={
                    "model": "deepseek-flash",
                    "choices": [
                        {
                            "message": {
                                "content": "OK",
                                "reasoning_content": "thinking steps",
                            },
                            "finish_reason": "stop",
                        }
                    ],
                    "usage": {
                        "prompt_tokens": 10,
                        "completion_tokens": 8,
                        "total_tokens": 18,
                        "completion_tokens_details": {"reasoning_tokens": 7},
                    },
                },
            )

        settings = DeepSeekSettings(
            base_url="https://example.test",
            api_key="test-key",
            chat_model="deepseek-v4-pro",
            utility_model="deepseek-flash",
        )
        client = DeepSeekClient(settings, transport=httpx.MockTransport(handler))
        try:
            response = await client.chat(
                [LlmMessage(role="user", content="hi")],
                model_role="utility",
                temperature=0.0,
                json_mode=True,
            )
        finally:
            await client.aclose()

        self.assertEqual(seen["path"], "/chat/completions")
        self.assertEqual(seen["auth"], "Bearer test-key")
        self.assertEqual(seen["payload"]["model"], "deepseek-flash")
        self.assertEqual(seen["payload"]["thinking"], {"type": "enabled"})
        self.assertEqual(seen["payload"]["reasoning_effort"], "low")
        self.assertEqual(seen["payload"]["response_format"], {"type": "json_object"})
        self.assertNotIn("max_tokens", seen["payload"])
        self.assertFalse(seen["payload"]["stream"])
        self.assertEqual(response.text, "OK")
        self.assertEqual(response.reasoning_content, "thinking steps")
        self.assertEqual(response.reasoning_tokens, 7)
        self.assertEqual(response.total_tokens, 18)

    async def test_sends_tools_and_parses_tool_calls(self) -> None:
        seen = {}

        def handler(request: httpx.Request) -> httpx.Response:
            seen["payload"] = json.loads(request.content)
            return httpx.Response(
                200,
                json={
                    "model": "deepseek-flash",
                    "choices": [
                        {
                            "message": {
                                "content": "",
                                "tool_calls": [
                                    {
                                        "id": "call_1",
                                        "type": "function",
                                        "function": {
                                            "name": "echo_text",
                                            "arguments": '{"text":"hi"}',
                                        },
                                    }
                                ],
                            },
                            "finish_reason": "tool_calls",
                        }
                    ],
                    "usage": {"prompt_tokens": 5, "completion_tokens": 2, "total_tokens": 7},
                },
            )

        settings = DeepSeekSettings(
            base_url="https://example.test",
            api_key="test-key",
            chat_model="deepseek-flash",
            utility_model="deepseek-flash",
        )
        client = DeepSeekClient(settings, transport=httpx.MockTransport(handler))
        tools = [
            LlmToolSpec(
                name="echo_text",
                description="echo",
                parameters={"type": "object", "properties": {}, "additionalProperties": False},
            )
        ]
        try:
            response = await client.chat(
                [
                    LlmMessage(role="user", content="echo"),
                    LlmMessage(
                        role="assistant",
                        content="",
                        tool_calls=(
                            LlmToolCall(id="call_0", name="echo_text", arguments="{}"),
                        ),
                    ),
                    LlmMessage(role="tool", content="result", tool_call_id="call_0"),
                ],
                tools=tools,
            )
        finally:
            await client.aclose()

        payload = seen["payload"]
        self.assertEqual(payload["tools"][0]["function"]["name"], "echo_text")
        self.assertEqual(payload["tool_choice"], "auto")
        self.assertEqual(payload["messages"][1]["tool_calls"][0]["function"]["name"], "echo_text")
        self.assertEqual(payload["messages"][2]["tool_call_id"], "call_0")
        self.assertEqual(response.tool_calls[0].name, "echo_text")
        self.assertEqual(response.tool_calls[0].arguments, '{"text":"hi"}')
        self.assertNotIn("max_tokens", payload)

    async def test_http_error_raises_without_key(self) -> None:
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(500, json={"error": {"message": "boom"}})

        settings = DeepSeekSettings(
            base_url="https://example.test",
            api_key="secret-test-key",
            chat_model="deepseek-v4-pro",
            utility_model="deepseek-flash",
        )
        client = DeepSeekClient(settings, transport=httpx.MockTransport(handler))
        try:
            with self.assertRaises(LlmError) as ctx:
                await client.chat([LlmMessage(role="user", content="hi")])
            self.assertIn("500", str(ctx.exception))
            self.assertNotIn("secret-test-key", str(ctx.exception))
        finally:
            await client.aclose()


class MemoryExtractorTest(unittest.IsolatedAsyncioTestCase):
    async def test_parses_and_validates_memories(self) -> None:
        payload = {
            "memories": [
                {
                    "content": "  用户喜欢   喝美式咖啡 ",
                    "kind": "preference",
                    "importance": 0.8,
                    "confidence": 0.9,
                },
                {
                    "content": "用户喜欢 喝美式咖啡",
                    "kind": "preference",
                    "importance": 0.8,
                    "confidence": 0.9,
                },
                {
                    "content": "低置信度内容",
                    "kind": "fact",
                    "importance": 0.5,
                    "confidence": 0.2,
                },
                {
                    "content": "用户住在上海",
                    "kind": "unknown_kind",
                    "importance": 5,
                    "confidence": 0.7,
                },
            ]
        }
        llm = FakeLlm([
            _response(
                json.dumps(payload, ensure_ascii=False),
                reasoning_content="extract thinking",
            )
        ])
        extractor = MemoryExtractor(llm, "记忆抽取器")
        result = await extractor.extract(
            scope=MemoryScope("group", "1"),
            user_id="123",
            user_text="我喜欢喝美式咖啡，住在上海",
            assistant_text="记住了",
        )
        items = result.memories

        self.assertEqual(len(items), 2)
        self.assertEqual(items[0].content, "用户喜欢 喝美式咖啡")
        self.assertEqual(items[0].kind, "preference")
        self.assertEqual(items[1].content, "用户住在上海")
        self.assertEqual(items[1].kind, "fact")
        self.assertEqual(items[1].importance, 1.0)
        self.assertEqual(items[0].reasoning_content, "extract thinking")
        self.assertIsNotNone(result.usage)
        self.assertGreaterEqual(result.latency_ms, 0)
        _, kwargs = llm.calls[0]
        self.assertEqual(kwargs["model_role"], "utility")
        self.assertTrue(kwargs["json_mode"])
        self.assertEqual(kwargs["temperature"], 0.0)
        self.assertNotIn("max_tokens", kwargs)


    async def test_explicit_remember_boosts_confidence(self) -> None:
        self.assertTrue(is_explicit_remember("记住我喜欢喝美式咖啡"))
        self.assertTrue(is_explicit_remember("请记住我住在上海"))
        self.assertTrue(is_explicit_remember("remember that I like coffee"))
        self.assertFalse(is_explicit_remember("你还记得我吗"))
        payload = {
            "memories": [
                {
                    "content": "用户喜欢喝美式咖啡",
                    "kind": "preference",
                    "importance": 0.3,
                    "confidence": 0.6,
                }
            ]
        }
        llm = FakeLlm([_response(json.dumps(payload, ensure_ascii=False))])
        extractor = MemoryExtractor(llm, "记忆抽取器")
        result = await extractor.extract(
            scope=MemoryScope("group", "1"),
            user_id="123",
            user_text="记住我喜欢喝美式咖啡",
            assistant_text="好的",
            explicit=True,
        )
        self.assertEqual(len(result.memories), 1)
        self.assertTrue(result.memories[0].explicit)
        self.assertGreaterEqual(result.memories[0].confidence, 0.9)
        self.assertGreaterEqual(result.memories[0].importance, 0.7)

    async def test_supersedes_accepts_only_existing_ids(self) -> None:
        existing = _memory_record("用户住在北京")
        unknown_id = uuid4()
        payload = {
            "memories": [
                {
                    "content": "用户住在上海",
                    "kind": "fact",
                    "importance": 0.8,
                    "confidence": 0.9,
                    "supersedes": [str(existing.id), str(unknown_id), "bad-id"],
                }
            ]
        }
        llm = FakeLlm([_response(json.dumps(payload, ensure_ascii=False))])
        result = await MemoryExtractor(llm, "记忆抽取器").extract(
            scope=MemoryScope("group", "1"),
            user_id="123",
            user_text="我搬去上海了",
            assistant_text="记住了",
            existing_memories=[existing],
        )
        self.assertEqual(len(result.memories), 1)
        self.assertEqual(result.memories[0].supersedes, (existing.id,))
        prompt_content = llm.calls[0][0][1].content
        self.assertIn(str(existing.id), prompt_content)


class QueryRewriterTest(unittest.IsolatedAsyncioTestCase):
    async def test_rewrites_and_dedupes_keywords(self) -> None:
        raw = json.dumps(
            {"query": "用户喜欢喝什么咖啡", "keywords": ["咖啡", "美式咖啡", "咖啡"]},
            ensure_ascii=False,
        )
        llm = FakeLlm([_response(raw)])
        rewriter = QueryRewriter(llm, "检索查询改写器")
        history = [
            StoredMessage(
                id=1,
                scope=MemoryScope("group", "1"),
                user_id="123",
                role="user",
                content="我喜欢喝咖啡",
                source_msg_id=None,
                token_count=None,
                metadata={},
                created_at=datetime.now(timezone.utc),
            )
        ]
        rewritten = await rewriter.rewrite("那我上次说的是什么？", history)
        self.assertEqual(rewritten.query, "用户喜欢喝什么咖啡")
        self.assertEqual(rewritten.keywords, ("咖啡", "美式咖啡"))
        self.assertIsNotNone(rewritten.usage)
        self.assertGreaterEqual(rewritten.latency_ms, 0)
        self.assertNotIn("max_tokens", llm.calls[0][1])

    async def test_falls_back_on_error(self) -> None:
        llm = FakeLlm([LlmError("boom")])
        rewriter = QueryRewriter(llm, "检索查询改写器")
        rewritten = await rewriter.rewrite("原消息", [])
        self.assertEqual(rewritten.query, "原消息")
        self.assertEqual(rewritten.keywords, ())


class SplitReplyTextTest(unittest.TestCase):
    def test_splits_long_text(self) -> None:
        text = ("第一段" * 300) + "\n" + ("第二段" * 300)
        chunks = split_reply_text(text, limit=200)
        self.assertGreater(len(chunks), 1)
        self.assertTrue(all(len(chunk) <= 200 for chunk in chunks))
        self.assertEqual("".join(chunks).replace("\n", ""), text.replace("\n", ""))

    def test_empty_text(self) -> None:
        self.assertEqual(split_reply_text("   "), [])


if __name__ == "__main__":
    unittest.main()
