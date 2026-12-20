#!/usr/bin/env python3
# Inari · PostgreSQL 记忆仓储实现（asyncpg + pgvector + pg_trgm）
# 文件：system/adapters/driven/persistence/postgres_memory.py
# 版本：随 Inari 仓库统一管理
# 依赖：asyncpg, json, math, ports.memory, typing, uuid
# 联动：被 composition.runtime, scripts.backfill_graph, scripts.eval_memory, scripts.rebuild_graph_projection, scripts.reindex_embeddings, tests.integration.test_chat_flow 等 导入
# 层级：Adapter — Driven / persistence
"""PostgreSQL 记忆仓储实现（asyncpg + pgvector + pg_trgm）。"""

from __future__ import annotations

from typing import Any
from uuid import UUID

import asyncpg

from adapters.driven.persistence.postgres_conversation import (
    PostgresConversationRepository,
)
from adapters.driven.persistence.postgres_identity import PostgresIdentityRepository
from adapters.driven.persistence.postgres_memory_mutations import (
    PostgresMemoryMutationRepository,
)
from adapters.driven.persistence.postgres_memory_queries import (
    PostgresMemoryQueryRepository,
)
from adapters.driven.persistence.postgres_turn_jobs import PostgresTurnJobRepository
from adapters.driven.persistence.postgres_usage import PostgresUsageRepository

from ports.context import IdentityMatch
from ports.memory import (
    ConversationSummary,
    LlmUsageRecord,
    MemoryEmbeddingCandidate,
    MemoryRecord,
    MemoryScope,
    ScoredMemory,
    StoredMessage,
    TurnJob,
)

class PostgresMemoryStore:
    """每个查询都显式带 scope，避免跨群/私聊泄漏。"""

    def __init__(self, pool: asyncpg.Pool) -> None:
        """初始化实例。"""
        self._conversation = PostgresConversationRepository(pool)
        self._identity = PostgresIdentityRepository(pool)
        self._mutations = PostgresMemoryMutationRepository(pool)
        self._queries = PostgresMemoryQueryRepository(pool)
        self._turn_jobs = PostgresTurnJobRepository(pool)
        self._usage = PostgresUsageRepository(pool)

    async def add_message(
        self,
        *,
        scope: MemoryScope,
        user_id: str,
        role: str,
        content: str,
        source_msg_id: int | None = None,
        token_count: int | None = None,
        metadata: dict[str, Any] | None = None,
        reasoning_content: str | None = None,
    ) -> StoredMessage:
        """add_message：实现PostgreSQL 记忆仓储实现（asyncpg + pgvector + pg_trgm）对应逻辑。

        Args:
            scope: 记忆作用域。（MemoryScope）
            user_id: QQ 用户 ID。（str）
            role: 参数。（str）
            content: 参数。（str）
            source_msg_id: 参数。（int | None）
            token_count: 参数。（int | None）
            metadata: 参数。（dict[str, Any] | None）
            reasoning_content: 参数。（str | None）

        Returns:
            StoredMessage。
        """
        return await self._conversation.add_message(
            scope=scope,
            user_id=user_id,
            role=role,
            content=content,
            source_msg_id=source_msg_id,
            token_count=token_count,
            metadata=metadata,
            reasoning_content=reasoning_content,
        )

    async def recent_messages(
        self, scope: MemoryScope, limit: int = 8
    ) -> list[StoredMessage]:
        """recent_messages：实现PostgreSQL 记忆仓储实现（asyncpg + pgvector + pg_trgm）对应逻辑。

        Args:
            scope: 记忆作用域。（MemoryScope）
            limit: 参数。（int）

        Returns:
            list[StoredMessage]。
        """
        return await self._conversation.recent_messages(scope, limit)

    async def recent_user_messages_excluding_scope(
        self, user_id: str, scope: MemoryScope, limit: int = 12
    ) -> list[StoredMessage]:
        """返回该用户在其他会话（私聊或其他群）中的近期消息。"""

        return await self._identity.recent_user_messages_excluding_scope(
            user_id, scope, limit
        )

    async def resolve_identity_mentions(
        self, text: str, limit: int = 8
    ) -> list[IdentityMatch]:
        """从一句话中解析出已知称呼对应的 QQ 候选身份。"""

        return await self._identity.resolve_identity_mentions(text, limit)

    async def list_user_aliases(
        self, *, subject_user_id: str | None = None, q: str | None = None, limit: int = 100
    ) -> list[dict[str, Any]]:
        return await self._identity.list_user_aliases(
            subject_user_id=subject_user_id, q=q, limit=limit
        )

    async def upsert_user_alias(
        self,
        *,
        alias: str,
        subject_user_id: str,
        source: str = "manual",
        confidence: float = 0.95,
    ) -> dict[str, Any]:
        return await self._identity.upsert_user_alias(
            alias=alias,
            subject_user_id=subject_user_id,
            source=source,
            confidence=confidence,
        )

    async def deactivate_user_alias(
        self, *, alias: str, subject_user_id: str
    ) -> bool:
        return await self._identity.deactivate_user_alias(
            alias=alias, subject_user_id=subject_user_id
        )

    async def recent_group_messages_for_user(
        self, user_id: str, limit: int = 12
    ) -> list[StoredMessage]:
        """返回该用户所在群（群成员档案或自身发言可证明）的近期消息，供私聊上下文使用。"""

        return await self._identity.recent_group_messages_for_user(user_id, limit)

    async def list_user_memory_scopes(self, user_id: str) -> list[MemoryScope]:
        """返回该用户有活跃记忆的 scope、私聊 scope，以及其所在群的 scope。"""

        return await self._identity.list_user_memory_scopes(user_id)

    async def add_memory(
        self,
        *,
        scope: MemoryScope,
        content: str,
        kind: str = "fact",
        subject_user_id: str | None = None,
        embedding: list[float] | None = None,
        embedding_model: str | None = None,
        importance: float = 0.5,
        confidence: float = 0.5,
        source_message_ids: list[int] | None = None,
        metadata: dict[str, Any] | None = None,
        reasoning_content: str | None = None,
    ) -> MemoryRecord:
        """add_memory：实现PostgreSQL 记忆仓储实现（asyncpg + pgvector + pg_trgm）对应逻辑。

        Args:
            scope: 记忆作用域。（MemoryScope）
            content: 参数。（str）
            kind: 参数。（str）
            subject_user_id: 参数。（str | None）
            embedding: 参数。（list[float] | None）
            embedding_model: 参数。（str | None）
            importance: 参数。（float）
            confidence: 参数。（float）
            source_message_ids: 参数。（list[int] | None）
            metadata: 参数。（dict[str, Any] | None）
            reasoning_content: 参数。（str | None）

        Returns:
            MemoryRecord。
        """
        return await self._mutations.add_memory(
            scope=scope,
            content=content,
            kind=kind,
            subject_user_id=subject_user_id,
            embedding=embedding,
            embedding_model=embedding_model,
            importance=importance,
            confidence=confidence,
            source_message_ids=source_message_ids,
            metadata=metadata,
            reasoning_content=reasoning_content,
        )

    async def find_exact_memory(
        self,
        scope: MemoryScope,
        content: str,
        *,
        subject_user_id: str | None = None,
        include_shared: bool = True,
    ) -> MemoryRecord | None:
        """find_exact_memory：实现PostgreSQL 记忆仓储实现（asyncpg + pgvector + pg_trgm）对应逻辑。

        Args:
            scope: 记忆作用域。（MemoryScope）
            content: 参数。（str）
            subject_user_id: 参数。（str | None）
            include_shared: 参数。（bool）

        Returns:
            MemoryRecord | None。
        """
        return await self._queries.find_exact_memory(
            scope,
            content,
            subject_user_id=subject_user_id,
            include_shared=include_shared,
        )

    async def vector_search(
        self,
        scope: MemoryScope,
        embedding: list[float],
        limit: int = 20,
        embedding_model: str | None = None,
        subject_user_id: str | None = None,
        include_shared: bool = True,
    ) -> list[ScoredMemory]:
        """vector_search：实现PostgreSQL 记忆仓储实现（asyncpg + pgvector + pg_trgm）对应逻辑。

        Args:
            scope: 记忆作用域。（MemoryScope）
            embedding: 参数。（list[float]）
            limit: 参数。（int）
            embedding_model: 参数。（str | None）
            subject_user_id: 参数。（str | None）
            include_shared: 参数。（bool）

        Returns:
            list[ScoredMemory]。
        """
        return await self._queries.vector_search(
            scope,
            embedding,
            limit,
            embedding_model,
            subject_user_id,
            include_shared,
        )

    async def keyword_search(
        self,
        scope: MemoryScope,
        keywords: list[str],
        limit: int = 20,
        subject_user_id: str | None = None,
        include_shared: bool = True,
    ) -> list[ScoredMemory]:
        """keyword_search：实现PostgreSQL 记忆仓储实现（asyncpg + pgvector + pg_trgm）对应逻辑。

        Args:
            scope: 记忆作用域。（MemoryScope）
            keywords: 参数。（list[str]）
            limit: 参数。（int）
            subject_user_id: 参数。（str | None）
            include_shared: 参数。（bool）

        Returns:
            list[ScoredMemory]。
        """
        return await self._queries.keyword_search(
            scope,
            keywords,
            limit,
            subject_user_id,
            include_shared,
        )

    async def list_memories(
        self,
        scope: MemoryScope,
        limit: int = 50,
        include_inactive: bool = False,
        subject_user_id: str | None = None,
    ) -> list[MemoryRecord]:
        """list_memories：实现PostgreSQL 记忆仓储实现（asyncpg + pgvector + pg_trgm）对应逻辑。

        Args:
            scope: 记忆作用域。（MemoryScope）
            limit: 参数。（int）
            include_inactive: 参数。（bool）
            subject_user_id: 参数。（str | None）

        Returns:
            list[MemoryRecord]。
        """
        return await self._queries.list_memories(
            scope,
            limit,
            include_inactive,
            subject_user_id,
        )

    async def get_memory(
        self, scope: MemoryScope, memory_id: UUID
    ) -> MemoryRecord | None:
        """get_memory：实现PostgreSQL 记忆仓储实现（asyncpg + pgvector + pg_trgm）对应逻辑。

        Args:
            scope: 记忆作用域。（MemoryScope）
            memory_id: 参数。（UUID）

        Returns:
            MemoryRecord | None。
        """
        return await self._queries.get_memory(scope, memory_id)

    async def update_memory_embedding(
        self,
        scope: MemoryScope,
        memory_id: UUID,
        embedding: list[float],
        embedding_model: str,
    ) -> bool:
        """update_memory_embedding：实现PostgreSQL 记忆仓储实现（asyncpg + pgvector + pg_trgm）对应逻辑。

        Args:
            scope: 记忆作用域。（MemoryScope）
            memory_id: 参数。（UUID）
            embedding: 参数。（list[float]）
            embedding_model: 参数。（str）

        Returns:
            bool。
        """
        return await self._mutations.update_memory_embedding(
            scope, memory_id, embedding, embedding_model
        )

    async def boost_memory(
        self,
        scope: MemoryScope,
        memory_id: UUID,
        *,
        confidence: float,
        importance: float,
        metadata: dict[str, Any] | None = None,
    ) -> bool:
        """boost_memory：实现PostgreSQL 记忆仓储实现（asyncpg + pgvector + pg_trgm）对应逻辑。

        Args:
            scope: 记忆作用域。（MemoryScope）
            memory_id: 参数。（UUID）
            confidence: 参数。（float）
            importance: 参数。（float）
            metadata: 参数。（dict[str, Any] | None）

        Returns:
            bool。
        """
        return await self._mutations.boost_memory(
            scope,
            memory_id,
            confidence=confidence,
            importance=importance,
            metadata=metadata,
        )

    async def supersede_memory(
        self,
        scope: MemoryScope,
        memory_id: UUID,
        new_memory_id: UUID,
    ) -> bool:
        """supersede_memory：实现PostgreSQL 记忆仓储实现（asyncpg + pgvector + pg_trgm）对应逻辑。

        Args:
            scope: 记忆作用域。（MemoryScope）
            memory_id: 参数。（UUID）
            new_memory_id: 参数。（UUID）

        Returns:
            bool。
        """
        return await self._mutations.supersede_memory(
            scope, memory_id, new_memory_id
        )

    async def update_memory_content(
        self,
        scope: MemoryScope,
        memory_id: UUID,
        content: str,
        *,
        embedding: list[float] | None = None,
        embedding_model: str | None = None,
        metadata_patch: dict[str, Any] | None = None,
    ) -> MemoryRecord | None:
        """更新记忆内容并按需重写向量/元数据；返回更新后的记录。"""

        return await self._mutations.update_memory_content(
            scope,
            memory_id,
            content,
            embedding=embedding,
            embedding_model=embedding_model,
            metadata_patch=metadata_patch,
        )

    async def list_embedding_reindex_candidates(
        self,
        *,
        scope: MemoryScope | None,
        embedding_model: str | None,
        embedding_dimension: int | None,
        force: bool,
        limit: int,
    ) -> list[MemoryEmbeddingCandidate]:
        """返回管理用向量重建候选；SQL 保持在持久化适配器内。"""

        return await self._queries.list_embedding_reindex_candidates(
            scope=scope,
            embedding_model=embedding_model,
            embedding_dimension=embedding_dimension,
            force=force,
            limit=limit,
        )

    async def deactivate_memory(self, scope: MemoryScope, memory_id: UUID) -> bool:
        """deactivate_memory：实现PostgreSQL 记忆仓储实现（asyncpg + pgvector + pg_trgm）对应逻辑。

        Args:
            scope: 记忆作用域。（MemoryScope）
            memory_id: 参数。（UUID）

        Returns:
            bool。
        """
        return await self._mutations.deactivate_memory(scope, memory_id)

    async def forget_memories(
        self, scope: MemoryScope, subject_user_id: str | None = None
    ) -> int:
        """forget_memories：实现PostgreSQL 记忆仓储实现（asyncpg + pgvector + pg_trgm）对应逻辑。

        Args:
            scope: 记忆作用域。（MemoryScope）
            subject_user_id: 参数。（str | None）

        Returns:
            int。
        """
        return await self._mutations.forget_memories(scope, subject_user_id)

    async def get_summary(self, scope: MemoryScope) -> str | None:
        """get_summary：实现PostgreSQL 记忆仓储实现（asyncpg + pgvector + pg_trgm）对应逻辑。

        Args:
            scope: 记忆作用域。（MemoryScope）

        Returns:
            str | None。
        """
        return await self._conversation.get_summary(scope)

    async def get_summary_record(
        self, scope: MemoryScope
    ) -> ConversationSummary | None:
        """get_summary_record：实现PostgreSQL 记忆仓储实现（asyncpg + pgvector + pg_trgm）对应逻辑。

        Args:
            scope: 记忆作用域。（MemoryScope）

        Returns:
            ConversationSummary | None。
        """
        return await self._conversation.get_summary_record(scope)

    async def upsert_summary(
        self,
        scope: MemoryScope,
        content: str,
        token_count: int | None = None,
        through_message_id: int | None = None,
    ) -> None:
        """upsert_summary：实现PostgreSQL 记忆仓储实现（asyncpg + pgvector + pg_trgm）对应逻辑。

        Args:
            scope: 记忆作用域。（MemoryScope）
            content: 参数。（str）
            token_count: 参数。（int | None）
            through_message_id: 参数。（int | None）

        Returns:
            None。
        """
        await self._conversation.upsert_summary(
            scope,
            content,
            token_count,
            through_message_id,
        )

    async def log_retrieval(
        self,
        *,
        scope: MemoryScope,
        query_text: str,
        memory_ids: list[UUID],
        scores: dict[str, Any],
        injected_tokens: int,
        request_id: str | None = None,
    ) -> None:
        """Delegate retrieval logging to the usage repository."""
        await self._usage.log_retrieval(
            scope=scope,
            query_text=query_text,
            memory_ids=memory_ids,
            scores=scores,
            injected_tokens=injected_tokens,
            request_id=request_id,
        )

    async def messages_after(
        self,
        scope: MemoryScope,
        after_message_id: int | None,
        limit: int = 30,
    ) -> list[StoredMessage]:
        """messages_after：实现PostgreSQL 记忆仓储实现（asyncpg + pgvector + pg_trgm）对应逻辑。

        Args:
            scope: 记忆作用域。（MemoryScope）
            after_message_id: 参数。（int | None）
            limit: 参数。（int）

        Returns:
            list[StoredMessage]。
        """
        return await self._conversation.messages_after(scope, after_message_id, limit)

    async def get_messages_by_ids(
        self, scope: MemoryScope, message_ids: list[int]
    ) -> list[StoredMessage]:
        """get_messages_by_ids：实现PostgreSQL 记忆仓储实现（asyncpg + pgvector + pg_trgm）对应逻辑。

        Args:
            scope: 记忆作用域。（MemoryScope）
            message_ids: 参数。（list[int]）

        Returns:
            list[StoredMessage]。
        """
        return await self._conversation.get_messages_by_ids(scope, message_ids)

    async def log_llm_usage(self, record: LlmUsageRecord) -> None:
        """Delegate LLM usage logging to the usage repository."""
        await self._usage.log_llm_usage(record)

    async def enqueue_turn_job(
        self,
        *,
        scope: MemoryScope,
        user_id: str,
        user_message_id: int,
        assistant_message_id: int,
        request_id: str | None = None,
        max_attempts: int = 3,
    ) -> int | None:
        """Delegate turn-job enqueue to the queue repository."""
        return await self._turn_jobs.enqueue_turn_job(
            scope=scope,
            user_id=user_id,
            user_message_id=user_message_id,
            assistant_message_id=assistant_message_id,
            request_id=request_id,
            max_attempts=max_attempts,
        )

    async def claim_turn_job(self) -> TurnJob | None:
        """Delegate atomic claim to the queue repository."""
        return await self._turn_jobs.claim_turn_job()

    async def mark_turn_job_done(self, job_id: int) -> bool:
        """Delegate completion transition to the queue repository."""
        return await self._turn_jobs.mark_turn_job_done(job_id)

    async def fail_turn_job(
        self,
        job_id: int,
        error_type: str,
        retry_delay_seconds: int,
    ) -> str | None:
        """Delegate retry/failure transition to the queue repository."""
        return await self._turn_jobs.fail_turn_job(
            job_id,
            error_type,
            retry_delay_seconds,
        )

    async def requeue_processing_jobs(self) -> int:
        """Delegate restart recovery to the queue repository."""
        return await self._turn_jobs.requeue_processing_jobs()
