#!/usr/bin/env python3
# Inari · test_llm_and_extraction
# 文件：system/tests/unit/test_llm_and_extraction.py
# 版本：随 Inari 仓库统一管理
# 依赖：adapters.driven.ai.deepseek, core.utils.text, datetime, httpx, json, ports.llm, ports.memory, shared.llm_settings, units.MemoryUnit.extraction, units.MemoryUnit.query_rewrite 等
# 联动：无直接导入方
# 层级：Test — 单元/集成测试

"""测试模块：system/tests/unit/test_llm_and_extraction.py。"""
from __future__ import annotations

import json
import unittest
from datetime import datetime, timezone
from uuid import uuid4

import httpx

from adapters.driven.ai.deepseek import DeepSeekClient
from core.utils.text import split_reply_text
from ports.llm import LlmError, LlmMessage, LlmResponse, LlmToolCall, LlmToolSpec
from ports.memory import MemoryRecord, MemoryScope, StoredMessage
from shared.llm_settings import DeepSeekSettings
from units.MemoryUnit.extraction import MemoryExtractor, is_explicit_remember
from units.MemoryUnit.query_rewrite import QueryRewriter


# ============================================================================
# 1. 主要实现
# ============================================================================
class FakeLlm:
    """FakeLlm：test_llm_and_extraction。"""
    def __init__(self, responses):
        """初始化实例。"""
        self.responses = list(responses)
        self.calls = []

    async def chat(self, messages, **kwargs):
        """chat：实现test_llm_and_extraction对应逻辑。

        Args:
            messages: 消息列表。
            kwargs: 可变关键字参数。
        """
        self.calls.append((list(messages), kwargs))
        response = self.responses.pop(0)
        if isinstance(response, Exception):
            raise response
        return response

    async def aclose(self) -> None:
        """aclose：实现test_llm_and_extraction对应逻辑。

        Returns:
            None。
        """
        return None


def _response(text: str, reasoning_content: str | None = None) -> LlmResponse:
    """_response：test_llm_and_extraction的内部辅助操作。

    Args:
        text: 文本内容。（str）
        reasoning_content: 参数。（str | None）

    Returns:
        LlmResponse。
    """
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
    """_memory_record：test_llm_and_extraction的内部辅助操作。

    Args:
        content: 参数。（str）

    Returns:
        MemoryRecord。
    """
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
    """DeepSeekClientTest：测试用例集合。"""
    async def test_payload_enables_high_thinking_and_selects_model(self) -> None:
        """测试用例：test_payload_enables_high_thinking_and_selects_model。"""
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
        self.assertEqual(seen["payload"]["reasoning_effort"], "high")
        self.assertEqual(seen["payload"]["response_format"], {"type": "json_object"})
        self.assertNotIn("max_tokens", seen["payload"])
        self.assertFalse(seen["payload"]["stream"])
        self.assertEqual(response.text, "OK")
        self.assertEqual(response.reasoning_content, "thinking steps")
        self.assertEqual(response.reasoning_tokens, 7)
        self.assertEqual(response.total_tokens, 18)

    async def test_sends_tools_and_parses_tool_calls(self) -> None:
        """测试用例：test_sends_tools_and_parses_tool_calls。"""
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
        """测试用例：test_http_error_raises_without_key。"""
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
    """MemoryExtractorTest：测试用例集合。"""
    async def test_parses_and_validates_memories(self) -> None:
        """测试用例：test_parses_and_validates_memories。"""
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


    async def test_drops_third_party_alias_as_self_claim(self) -> None:
        """第三人称举例中的称呼不能误抽成用户自称。"""
        payload = {
            "memories": [
                {
                    "content": "用户喜欢以群昵称「纸阁下」称呼自己",
                    "kind": "preference",
                    "importance": 0.8,
                    "confidence": 0.8,
                }
            ]
        }
        llm = FakeLlm([_response(json.dumps(payload, ensure_ascii=False))])
        result = await MemoryExtractor(llm, "记忆抽取器").extract(
            scope=MemoryScope("group", "1"),
            user_id="763148834",
            user_text="当然，如果你喜欢的话，你直接叫别人的群昵称也可以，比如说纸阁下，我就挺喜欢的",
            assistant_text="记着了",
        )
        self.assertEqual(result.memories, [])

    async def test_parses_group_shared_definition_flag(self) -> None:
        """群聊通用定义可标记 shared，私聊中即使模型返回 true 也不生效。"""
        payload = {
            "memories": [
                {
                    "content": "群内「老牧师」指一个人宁静、祥和、令人向往",
                    "kind": "fact",
                    "importance": 0.6,
                    "confidence": 0.8,
                    "shared": True,
                }
            ]
        }
        group_result = await MemoryExtractor(
            FakeLlm([_response(json.dumps(payload, ensure_ascii=False))]), "记忆抽取器"
        ).extract(
            scope=MemoryScope("group", "1017102378"),
            user_id="2781401562",
            user_text="老牧师是指一个人宁静，祥和，令人向往",
            assistant_text="记下了",
        )
        self.assertTrue(group_result.memories[0].shared)
        private_result = await MemoryExtractor(
            FakeLlm([_response(json.dumps(payload, ensure_ascii=False))]), "记忆抽取器"
        ).extract(
            scope=MemoryScope("private", "2781401562"),
            user_id="2781401562",
            user_text="老牧师是指一个人宁静，祥和，令人向往",
            assistant_text="记下了",
        )
        self.assertFalse(private_result.memories[0].shared)

    async def test_explicit_remember_boosts_confidence(self) -> None:
        """测试用例：test_explicit_remember_boosts_confidence。"""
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
        """测试用例：test_supersedes_accepts_only_existing_ids。"""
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
    """QueryRewriterTest：测试用例集合。"""
    async def test_rewrites_and_dedupes_keywords(self) -> None:
        """测试用例：test_rewrites_and_dedupes_keywords。"""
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
        """测试用例：test_falls_back_on_error。"""
        llm = FakeLlm([LlmError("boom")])
        rewriter = QueryRewriter(llm, "检索查询改写器")
        rewritten = await rewriter.rewrite("原消息", [])
        self.assertEqual(rewritten.query, "原消息")
        self.assertEqual(rewritten.keywords, ())


class SplitReplyTextTest(unittest.TestCase):
    """SplitReplyTextTest：测试用例集合。"""
    def test_splits_long_text(self) -> None:
        """测试用例：test_splits_long_text。"""
        text = ("第一段" * 300) + "\n" + ("第二段" * 300)
        chunks = split_reply_text(text, limit=200)
        self.assertGreater(len(chunks), 1)
        self.assertTrue(all(len(chunk) <= 200 for chunk in chunks))
        self.assertEqual("".join(chunks).replace("\n", ""), text.replace("\n", ""))

    def test_empty_text(self) -> None:
        """测试用例：test_empty_text。"""
        self.assertEqual(split_reply_text("   "), [])


if __name__ == "__main__":
    unittest.main()
