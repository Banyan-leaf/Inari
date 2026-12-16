"""对话上下文管线：最近消息、query rewrite、记忆/图谱检索与预算组装。"""

from __future__ import annotations

from dataclasses import dataclass
import logging
from typing import Sequence

from ports.context import MemoryRetriever, QueryRewriter, RewrittenQuery
from ports.embedding import EmbeddingProvider
from ports.graph import GraphContextProvider
from ports.memory import (
    HybridMemoryHit,
    MemoryRecord,
    MemoryScope,
    MemoryStore,
    StoredMessage,
)
from shared.chat_settings import ChatRuntimeSettings
from shared.memory_settings import MemorySettings

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class PreparedContext:
    history: tuple[StoredMessage, ...]
    rewritten: RewrittenQuery
    bundle: object
    graph_block: str


class ContextPipeline:
    def __init__(
        self,
        *,
        store: MemoryStore,
        retriever: MemoryRetriever,
        context_builder,
        query_rewriter: QueryRewriter | None,
        embedding_provider: EmbeddingProvider | None,
        graph_service: GraphContextProvider | None,
        chat_settings: ChatRuntimeSettings,
        memory_settings: MemorySettings,
    ) -> None:
        self._store = store
        self._retriever = retriever
        self._context_builder = context_builder
        self._query_rewriter = query_rewriter
        self._embedding_provider = embedding_provider
        self._graph_service = graph_service
        self._chat_settings = chat_settings
        self._memory_settings = memory_settings

    async def build(
        self, scope: MemoryScope, user_id: str, text: str
    ) -> PreparedContext:
        history = await self._safe_recent_messages(scope)
        rewritten = await self._rewrite_query(text, history)
        query_embedding = await self._embed_query(rewritten.query)
        query_embedding_model = (
            self._embedding_provider.model
            if query_embedding is not None and self._embedding_provider is not None
            else None
        )
        hits = await self._safe_retrieve(
            scope, rewritten, query_embedding, query_embedding_model
        )
        summary = await self._safe_summary(scope)
        bundle = self._context_builder.build(history, hits, summary=summary)
        graph_block = await self._safe_graph_context(
            scope, user_id, rewritten.query, list(rewritten.keywords)
        )
        return PreparedContext(
            history=tuple(history),
            rewritten=rewritten,
            bundle=bundle,
            graph_block=graph_block,
        )

    async def candidate_memories(
        self, scope: MemoryScope, user_text: str
    ) -> list[MemoryRecord]:
        query_embedding = await self._embed_query(user_text)
        embedding_model = (
            self._embedding_provider.model
            if query_embedding is not None and self._embedding_provider is not None
            else None
        )
        try:
            hits = await self._retriever.retrieve(
                scope,
                user_text,
                query_embedding=query_embedding,
                query_embedding_model=embedding_model,
                top_n=10,
            )
            return [hit.memory for hit in hits]
        except Exception as exc:  # noqa: BLE001 - extraction can proceed without candidates
            logger.warning("candidate memory lookup failed: %s", type(exc).__name__)
            return []

    async def _safe_recent_messages(self, scope: MemoryScope) -> list[StoredMessage]:
        if self._memory_settings.recent_messages <= 0:
            return []
        try:
            return await self._store.recent_messages(
                scope, limit=self._memory_settings.recent_messages
            )
        except Exception as exc:  # noqa: BLE001 - degrade to no history
            logger.warning("recent message lookup failed: %s", type(exc).__name__)
            return []

    async def _rewrite_query(
        self, current_text: str, history: list[StoredMessage]
    ) -> RewrittenQuery:
        if (
            self._chat_settings.query_rewrite_enabled
            and self._query_rewriter is not None
            and history
        ):
            try:
                return await self._query_rewriter.rewrite(current_text, history)
            except Exception as exc:  # noqa: BLE001 - must degrade to raw query
                logger.warning("query rewrite failed: %s", type(exc).__name__)
        return RewrittenQuery(query=current_text.strip(), keywords=())

    async def _embed_query(self, query: str) -> list[float] | None:
        if self._embedding_provider is None or not query.strip():
            return None
        try:
            vectors = await self._embedding_provider.embed([query])
            return vectors[0] if vectors else None
        except Exception as exc:  # noqa: BLE001 - embedding failure degrades to keyword
            logger.warning(
                "query embedding failed; keyword fallback: %s", type(exc).__name__
            )
            return None

    async def _safe_retrieve(
        self,
        scope: MemoryScope,
        rewritten: RewrittenQuery,
        query_embedding: list[float] | None = None,
        query_embedding_model: str | None = None,
    ) -> Sequence[HybridMemoryHit]:
        try:
            return await self._retriever.retrieve(
                scope,
                rewritten.query,
                query_embedding=query_embedding,
                query_embedding_model=query_embedding_model,
                keywords=list(rewritten.keywords),
            )
        except Exception as exc:  # noqa: BLE001 - degrade to no memories
            logger.warning("memory retrieval failed: %s", type(exc).__name__)
            return []

    async def _safe_summary(self, scope: MemoryScope) -> str | None:
        try:
            return await self._store.get_summary(scope)
        except Exception as exc:  # noqa: BLE001
            logger.warning("summary lookup failed: %s", type(exc).__name__)
            return None

    async def _safe_graph_context(
        self,
        scope: MemoryScope,
        user_id: str,
        query_text: str,
        keywords: list[str],
    ) -> str:
        if self._graph_service is None:
            return ""
        try:
            return await self._graph_service.retrieve_block(
                scope, user_id, query_text, keywords
            )
        except Exception as exc:  # noqa: BLE001 - graph degrades to memory path
            logger.warning("graph context failed: %s", type(exc).__name__)
            return ""
