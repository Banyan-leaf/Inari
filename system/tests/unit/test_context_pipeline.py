from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace
import unittest
from uuid import uuid4

from core.context.pipeline import ContextPipeline
from core.dialog.builder import DialogBuilder
from ports.context import RewrittenQuery
from ports.memory import MemoryScope, StoredMessage
from shared.chat_settings import ChatRuntimeSettings
from shared.memory_settings import MemorySettings


class FakeStore:
    def __init__(self) -> None:
        self.scope = MemoryScope("private", "1")
        now = datetime.now(timezone.utc)
        self.messages = [
            StoredMessage(
                id=1,
                scope=self.scope,
                user_id="1",
                role="user",
                content="旧消息",
                source_msg_id=1,
                token_count=2,
                metadata={},
                created_at=now,
            )
        ]

    async def recent_messages(self, scope, limit=8):
        return list(self.messages)

    async def get_summary(self, scope):
        return "会话摘要"


class FakeRewriter:
    def __init__(self) -> None:
        self.calls = []

    async def rewrite(self, text, history):
        self.calls.append((text, history))
        return RewrittenQuery(
            query="改写后的查询",
            keywords=("关键词",),
            usage=object(),
            latency_ms=12,
        )


class FakeEmbedding:
    model = "fake-embedding"

    async def embed(self, texts):
        return [[0.1, 0.2]]


class FakeRetriever:
    def __init__(self, fail: bool = False) -> None:
        self.fail = fail
        self.calls = []

    async def retrieve(self, scope, query, **kwargs):
        self.calls.append((scope, query, kwargs))
        if self.fail:
            raise RuntimeError("retrieval down")
        return []


class FakeGraph:
    async def retrieve_block(self, scope, user_id, query, keywords):
        return f"<graph_data>{query}:{','.join(keywords)}</graph_data>"


class FakeBuilder:
    def build(self, history, hits, summary=None):
        return SimpleNamespace(
            recent_messages=tuple(history),
            memories=tuple(hits),
            memory_block=f"<memory_data>{summary}</memory_data>",
            memory_ids=(),
            estimated_tokens=7,
        )


def pipeline(**overrides):
    values = {
        "store": FakeStore(),
        "retriever": FakeRetriever(),
        "context_builder": FakeBuilder(),
        "query_rewriter": FakeRewriter(),
        "embedding_provider": FakeEmbedding(),
        "graph_service": FakeGraph(),
        "chat_settings": ChatRuntimeSettings(),
        "memory_settings": MemorySettings(),
    }
    values.update(overrides)
    return ContextPipeline(**values)


class ContextPipelineTest(unittest.IsolatedAsyncioTestCase):
    async def test_build_assembles_history_rewrite_retrieval_summary_and_graph(self) -> None:
        rewriter = FakeRewriter()
        retriever = FakeRetriever()
        prepared = await pipeline(query_rewriter=rewriter, retriever=retriever).build(
            MemoryScope("private", "1"), "1", "当前消息"
        )
        self.assertEqual(prepared.history[0].content, "旧消息")
        self.assertEqual(prepared.rewritten.query, "改写后的查询")
        self.assertEqual(prepared.bundle.estimated_tokens, 7)
        self.assertIn("<graph_data>改写后的查询:关键词</graph_data>", prepared.graph_block)
        self.assertEqual(rewriter.calls[0][0], "当前消息")
        scope, query, kwargs = retriever.calls[0]
        self.assertEqual(query, "改写后的查询")
        self.assertEqual(kwargs["keywords"], ["关键词"])
        self.assertEqual(kwargs["query_embedding"], [0.1, 0.2])
        self.assertEqual(kwargs["query_embedding_model"], "fake-embedding")

    async def test_retrieval_failure_degrades_to_empty_context(self) -> None:
        prepared = await pipeline(retriever=FakeRetriever(fail=True)).build(
            MemoryScope("private", "1"), "1", "当前消息"
        )
        self.assertEqual(prepared.bundle.memories, ())
        self.assertEqual(prepared.bundle.estimated_tokens, 7)


class DialogBuilderTest(unittest.TestCase):
    def test_builds_system_history_and_current_message(self) -> None:
        now = datetime.now(timezone.utc)
        history = [
            StoredMessage(1, MemoryScope("private", "1"), "1", "system", "隐藏", None, None, {}, now),
            StoredMessage(2, MemoryScope("private", "1"), "1", "user", "旧问", None, None, {}, now),
            StoredMessage(3, MemoryScope("private", "1"), "1", "assistant", "旧答", None, None, {}, now),
        ]
        messages = DialogBuilder("人格").build(
            "<memory_data>记忆</memory_data>", history, "新问", "<graph_data>图谱</graph_data>"
        )
        self.assertEqual(messages[0].role, "system")
        self.assertIn("人格", messages[0].content)
        self.assertIn("<memory_data>记忆</memory_data>", messages[0].content)
        self.assertIn("<graph_data>图谱</graph_data>", messages[0].content)
        self.assertEqual([m.content for m in messages[1:]], ["旧问", "旧答", "新问"])


if __name__ == "__main__":
    unittest.main()
