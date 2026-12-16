#!/usr/bin/env python3
# Inari · test_context_pipeline
# 文件：system/tests/unit/test_context_pipeline.py
# 版本：随 Inari 仓库统一管理
# 依赖：core.context.pipeline, core.dialog.builder, core.utils.text, datetime, ports.chat, ports.context, ports.memory, shared.chat_settings, shared.memory_settings, types, unittest, uuid
# 联动：无直接导入方
# 层级：Test — 单元/集成测试

"""测试模块：system/tests/unit/test_context_pipeline.py。"""
from __future__ import annotations

from datetime import datetime, timezone
from types import SimpleNamespace
import unittest
from uuid import uuid4

from core.context.pipeline import ContextPipeline
from core.dialog.builder import DialogBuilder
from core.utils.text import clean_display_name, display_name_for
from ports.chat import ActorIdentity
from ports.context import RewrittenQuery
from ports.memory import MemoryScope, StoredMessage
from shared.chat_settings import ChatRuntimeSettings
from shared.memory_settings import MemorySettings


# ============================================================================
# 1. 主要实现
# ============================================================================
class FakeStore:
    """FakeStore：test_context_pipeline。"""
    def __init__(self) -> None:
        """初始化实例。"""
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
        """recent_messages：实现test_context_pipeline对应逻辑。

        Args:
            scope: 记忆作用域。
            limit: 参数。
        """
        return list(self.messages)

    async def get_summary(self, scope):
        """get_summary：实现test_context_pipeline对应逻辑。

        Args:
            scope: 记忆作用域。
        """
        return "会话摘要"


class FakeRewriter:
    """FakeRewriter：test_context_pipeline。"""
    def __init__(self) -> None:
        """初始化实例。"""
        self.calls = []

    async def rewrite(self, text, history):
        """rewrite：实现test_context_pipeline对应逻辑。

        Args:
            text: 文本内容。
            history: 参数。
        """
        self.calls.append((text, history))
        return RewrittenQuery(
            query="改写后的查询",
            keywords=("关键词",),
            usage=object(),
            latency_ms=12,
        )


class FakeEmbedding:
    """FakeEmbedding：test_context_pipeline。"""
    model = "fake-embedding"

    async def embed(self, texts):
        """embed：实现test_context_pipeline对应逻辑。

        Args:
            texts: 参数。
        """
        return [[0.1, 0.2]]


class FakeRetriever:
    """FakeRetriever：test_context_pipeline。"""
    def __init__(self, fail: bool = False) -> None:
        """初始化实例。"""
        self.fail = fail
        self.calls = []

    async def retrieve(self, scope, query, **kwargs):
        """retrieve：实现test_context_pipeline对应逻辑。

        Args:
            scope: 记忆作用域。
            query: 参数。
            kwargs: 可变关键字参数。
        """
        self.calls.append((scope, query, kwargs))
        if self.fail:
            raise RuntimeError("retrieval down")
        return []


class FakeGraph:
    """FakeGraph：test_context_pipeline。"""
    async def retrieve_block(self, scope, user_id, query, keywords):
        """retrieve_block：实现test_context_pipeline对应逻辑。

        Args:
            scope: 记忆作用域。
            user_id: QQ 用户 ID。
            query: 参数。
            keywords: 参数。
        """
        return f"<graph_data>{query}:{','.join(keywords)}</graph_data>"


class FakeBuilder:
    """FakeBuilder：test_context_pipeline。"""
    def __init__(self) -> None:
        """初始化实例。"""
        self.current_user_id = None

    def build(self, history, hits, summary=None, current_user_id=None):
        """build：实现test_context_pipeline对应逻辑。

        Args:
            history: 参数。
            hits: 参数。
            summary: 参数。
            current_user_id: 参数。
        """
        self.current_user_id = current_user_id
        return SimpleNamespace(
            recent_messages=tuple(history),
            memories=tuple(hits),
            memory_block=f"<memory_data>{summary}</memory_data>",
            memory_ids=(),
            estimated_tokens=7,
        )


def pipeline(**overrides):
    """pipeline：实现test_context_pipeline对应逻辑。

    Args:
        overrides: 可变关键字参数。
    """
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
    """ContextPipelineTest：测试用例集合。"""
    async def test_build_assembles_history_rewrite_retrieval_summary_and_graph(self) -> None:
        """测试用例：test_build_assembles_history_rewrite_retrieval_summary_and_graph。"""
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
        """测试用例：test_retrieval_failure_degrades_to_empty_context。"""
        prepared = await pipeline(retriever=FakeRetriever(fail=True)).build(
            MemoryScope("private", "1"), "1", "当前消息"
        )
        self.assertEqual(prepared.bundle.memories, ())
        self.assertEqual(prepared.bundle.estimated_tokens, 7)


    async def test_group_retrieval_passes_current_user_subject(self) -> None:
        """测试用例：test_group_retrieval_passes_current_user_subject。"""
        retriever = FakeRetriever()
        builder = FakeBuilder()
        await pipeline(retriever=retriever, context_builder=builder).build(
            MemoryScope("group", "9"), "111", "当前消息"
        )
        self.assertEqual(retriever.calls[0][2]["subject_user_id"], "111")
        self.assertEqual(builder.current_user_id, "111")


class DisplayNameTest(unittest.TestCase):
    """DisplayNameTest：测试用例集合。"""
    def test_group_prefers_card_then_nickname(self) -> None:
        """测试用例：test_group_prefers_card_then_nickname。"""
        self.assertEqual(
            display_name_for(card="群名片", nickname="QQ昵称", user_id="111", is_group=True),
            "群名片",
        )
        self.assertEqual(
            display_name_for(card="", nickname="QQ昵称", user_id="111", is_group=True),
            "QQ昵称",
        )
        self.assertEqual(
            display_name_for(card="群名片", nickname="QQ昵称", user_id="111", is_group=False),
            "QQ昵称",
        )
        self.assertEqual(
            display_name_for(card="<坏>", nickname="QQ昵称", user_id="111", is_group=True),
            "<坏>",
        )
        self.assertEqual(
            clean_display_name("<坏>"),
            "&lt;坏&gt;",
        )


class DialogBuilderTest(unittest.TestCase):
    """DialogBuilderTest：测试用例集合。"""
    def test_builds_system_history_and_current_message(self) -> None:
        """测试用例：test_builds_system_history_and_current_message。"""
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

    def test_group_dialog_includes_speaker_identity_and_history_labels(self) -> None:
        """测试用例：test_group_dialog_includes_speaker_identity_and_history_labels。"""
        now = datetime.now(timezone.utc)
        history = [
            StoredMessage(2, MemoryScope("group", "9"), "222", "user", "旧问", None, None, {}, now),
            StoredMessage(3, MemoryScope("group", "9"), "222", "assistant", "旧答", None, None, {}, now),
        ]
        identity = ActorIdentity(platform="qq", user_id="111", display_name="策划-小明")
        messages = DialogBuilder("人格").build(
            "<memory_data>记忆</memory_data>",
            history,
            "新问",
            identity=identity,
            group_id="9",
            is_group=True,
        )
        self.assertIn('<current_speaker platform="qq" user_id="111" display_name="策划-小明" group_id="9"', messages[0].content)
        self.assertEqual(messages[1].content, "[QQ:222] 旧问")
        self.assertEqual(messages[2].content, "旧答")
        self.assertEqual(messages[3].content, "[QQ:111 | 策划-小明] 新问")


if __name__ == "__main__":
    unittest.main()
