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


class ScopedStore(FakeStore):
    """带跨作用域用户记忆列表的 FakeStore。"""
    async def list_user_memory_scopes(self, user_id):
        return [
            MemoryScope("private", "111"),
            MemoryScope("group", "9"),
            MemoryScope("group", "101"),
        ]

    async def recent_user_messages_excluding_scope(self, user_id, scope, limit=12):
        if scope.type != "group":
            return []
        now = datetime.now(timezone.utc)
        return [
            StoredMessage(
                id=2,
                scope=MemoryScope("private", "111"),
                user_id="111",
                role="user",
                content="1+1等于几，先不要回答",
                source_msg_id=2,
                token_count=5,
                metadata={},
                created_at=now,
            ),
            StoredMessage(
                id=3,
                scope=MemoryScope("private", "111"),
                user_id="111",
                role="assistant",
                content="好，等你在群里再问",
                source_msg_id=3,
                token_count=5,
                metadata={},
                created_at=now,
            ),
        ]


    async def resolve_identity_mentions(self, text, limit=8):
        if "小纸" in text:
            return [
                {
                    "alias": "小纸",
                    "subject_user_id": "2781401562",
                    "source": "manual",
                    "confidence": 0.95,
                    "qq_nickname": "面巾纸",
                    "group_cards": "纸♭",
                }
            ]
        return []

    async def recent_group_messages_for_user(self, user_id, limit=12):
        now = datetime.now(timezone.utc)
        return [
            StoredMessage(
                id=4,
                scope=MemoryScope("group", "101"),
                user_id="222",
                role="user",
                content="老牧师是指一个人宁静、祥和、令人向往",
                source_msg_id=4,
                token_count=5,
                metadata={"display_name": "纸♭"},
                created_at=now,
            )
        ]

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
    store = values["store"]
    if isinstance(store, ScopedStore):
        values.setdefault("identity_store", store)
        values.setdefault("cross_scope_store", store)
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


    async def test_group_retrieval_also_includes_user_private_and_other_group_memories(self) -> None:
        """群聊检索应纳入该用户的私聊记忆和其他群的个人记忆。"""
        retriever = FakeRetriever()
        await pipeline(store=ScopedStore(), retriever=retriever).build(
            MemoryScope("group", "9"), "111", "当前消息"
        )
        scopes = [(call[0].type, call[0].id) for call in retriever.calls]
        self.assertIn(("group", "9"), scopes)
        self.assertIn(("private", "111"), scopes)
        self.assertIn(("group", "101"), scopes)
        by_scope = {(call[0].type, call[0].id): call[2] for call in retriever.calls}
        self.assertTrue(by_scope[("group", "9")].get("include_shared", True))
        self.assertIsNone(by_scope[("private", "111")]["subject_user_id"])
        self.assertTrue(by_scope[("private", "111")]["include_shared"])
        self.assertEqual(by_scope[("group", "101")]["subject_user_id"], "111")
        self.assertFalse(by_scope[("group", "101")]["include_shared"])

    async def test_group_context_includes_user_private_recent_messages(self) -> None:
        """群聊上下文中应包含该用户在其他会话的近期消息（如私聊的 1+1）。"""
        prepared = await pipeline(store=ScopedStore()).build(
            MemoryScope("group", "9"), "111", "刚才我在私聊问了什么"
        )
        self.assertIn("<cross_scope_history", prepared.cross_scope_block)
        self.assertIn("[私聊] user: 1+1等于几，先不要回答", prepared.cross_scope_block)
        self.assertIn("[私聊] assistant: 好，等你在群里再问", prepared.cross_scope_block)

    async def test_private_retrieval_includes_user_group_memories(self) -> None:
        """私聊检索应纳入该用户在群里的个人记忆，但不带入群共享记忆。"""
        retriever = FakeRetriever()
        await pipeline(store=ScopedStore(), retriever=retriever).build(
            MemoryScope("private", "111"), "111", "当前消息"
        )
        by_scope = {(call[0].type, call[0].id): call[2] for call in retriever.calls}
        self.assertIn(("group", "9"), by_scope)
        self.assertIn(("group", "101"), by_scope)
        self.assertEqual(by_scope[("group", "9")]["subject_user_id"], "111")
        self.assertTrue(by_scope[("group", "9")]["include_shared"])
        self.assertIsNone(by_scope[("private", "111")]["subject_user_id"])

    async def test_identity_alias_is_resolved_and_expands_query(self) -> None:
        """私聊提到“小纸”时应解析出 QQ 候选，并把纸♭/面巾纸加入检索词。"""
        retriever = FakeRetriever()
        prepared = await pipeline(store=ScopedStore(), retriever=retriever).build(
            MemoryScope("private", "111"), "111", "小纸说的老牧师还记得吗"
        )
        self.assertIn("<known_identities", prepared.identity_block)
        self.assertIn("QQ 2781401562", prepared.identity_block)
        self.assertIn("纸♭", prepared.identity_block)
        self.assertIn("纸♭", retriever.calls[0][1])
        self.assertIn("面巾纸", retriever.calls[0][1])

    async def test_private_context_includes_recent_group_messages(self) -> None:
        """私聊的跨会话上下文应包含用户所在群的近期消息。"""
        prepared = await pipeline(store=ScopedStore()).build(
            MemoryScope("private", "111"), "111", "刚才群里的老牧师是什么"
        )
        self.assertIn("[群聊:101]", prepared.cross_scope_block)
        self.assertIn("老牧师是指一个人宁静、祥和、令人向往", prepared.cross_scope_block)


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
            StoredMessage(2, MemoryScope("group", "9"), "222", "user", "旧问", None, None, {"display_name": "纸♭"}, now),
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
        self.assertEqual(messages[1].content, "[QQ:222 | 纸♭] 旧问")
        self.assertEqual(messages[2].content, "旧答")
        self.assertEqual(messages[3].content, "[QQ:111 | 策划-小明] 新问")

    def test_dialog_injects_cross_scope_history_block(self) -> None:
        """测试用例：其他会话历史块应注入系统提示。"""
        messages = DialogBuilder("人格").build(
            "<memory_data>记忆</memory_data>",
            [],
            "群里的问题",
            cross_scope_block="<cross_scope_history>私聊内容</cross_scope_history>",
        )
        self.assertIn("<cross_scope_history>私聊内容</cross_scope_history>", messages[0].content)

    def test_group_history_without_display_name_falls_back_to_qq_id(self) -> None:
        """测试用例：历史消息缺少昵称时回退 QQ 号标签。"""
        now = datetime.now(timezone.utc)
        history = [
            StoredMessage(2, MemoryScope("group", "9"), "222", "user", "旧问", None, None, {}, now),
        ]
        identity = ActorIdentity(platform="qq", user_id="111", display_name="新问者")
        messages = DialogBuilder("人格").build(
            "<memory_data>记忆</memory_data>", history, "新问", identity=identity, group_id="9", is_group=True
        )
        self.assertEqual(messages[1].content, "[QQ:222] 旧问")


    def test_dialog_injects_identity_block(self) -> None:
        """身份解析块应注入系统提示。"""
        messages = DialogBuilder("人格").build(
            "<memory_data>记忆</memory_data>",
            [],
            "小纸是谁",
            identity_block="<known_identities>小纸→2781401562</known_identities>",
        )
        self.assertIn("<known_identities>小纸→2781401562</known_identities>", messages[0].content)

if __name__ == "__main__":
    unittest.main()
