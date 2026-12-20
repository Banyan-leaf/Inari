#!/usr/bin/env python3
# Inari · 记忆端口：领域层只依赖这里的数据结构与抽象
# 文件：system/ports/db/memory.py
# 版本：随 Inari 仓库统一管理
# 依赖：dataclasses, datetime, typing, uuid
# 联动：被 ports.memory, tests.unit.test_chat_module 导入
# 层级：L0 — Ports
"""记忆端口：领域层只依赖这里的数据结构与抽象。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal, Protocol
from uuid import UUID

ScopeType = Literal["group", "private"]


# ============================================================================
# 1. 主要实现
# ============================================================================
@dataclass(frozen=True, slots=True)
class MemoryScope:
    """MemoryScope：记忆端口：领域层只依赖这里的数据结构与抽象。"""
    type: ScopeType
    id: str

    def __post_init__(self) -> None:
        """__post_init__：记忆端口：领域层只依赖这里的数据结构与抽象的内部辅助操作。

        Returns:
            None。
        """
        if self.type not in ("group", "private"):
            raise ValueError("scope type must be 'group' or 'private'")
        if not self.id.strip():
            raise ValueError("scope id must be non-empty")

    @classmethod
    def parse(cls, raw: str) -> "MemoryScope":
        """parse：实现记忆端口：领域层只依赖这里的数据结构与抽象对应逻辑。

        Args:
            raw: 参数。（str）

        Returns:
            'MemoryScope'。
        """
        prefix, sep, value = raw.partition(":")
        if not sep or prefix not in ("group", "private") or not value.strip():
            raise ValueError("scope must look like 'group:<id>' or 'private:<id>'")
        return cls(type=prefix, id=value.strip())  # type: ignore[arg-type]

    def __str__(self) -> str:
        """返回可读字符串表示。"""
        return f"{self.type}:{self.id}"


@dataclass(frozen=True, slots=True)
class StoredMessage:
    """StoredMessage：记忆端口：领域层只依赖这里的数据结构与抽象。"""
    id: int
    scope: MemoryScope
    user_id: str
    role: str
    content: str
    source_msg_id: int | None
    token_count: int | None
    metadata: dict[str, Any]
    created_at: datetime
    reasoning_content: str | None = None


@dataclass(frozen=True, slots=True)
class MemoryRecord:
    """MemoryRecord：记忆端口：领域层只依赖这里的数据结构与抽象。"""
    id: UUID
    scope: MemoryScope
    subject_user_id: str | None
    kind: str
    content: str
    importance: float
    confidence: float
    source_message_ids: tuple[int, ...]
    valid_from: datetime
    valid_to: datetime | None
    is_active: bool
    metadata: dict[str, Any]
    embedding_model: str | None
    embedding_dim: int | None
    created_at: datetime
    updated_at: datetime
    reasoning_content: str | None = None
    superseded_by: UUID | None = None


@dataclass(frozen=True, slots=True)
class MemoryEmbeddingCandidate:
    """需要检查或重建向量的最小记忆投影。"""

    id: UUID
    scope: MemoryScope
    content: str


@dataclass(frozen=True, slots=True)
class ScoredMemory:
    """ScoredMemory：记忆端口：领域层只依赖这里的数据结构与抽象。"""
    memory: MemoryRecord
    score: float


@dataclass(frozen=True, slots=True)
class HybridMemoryHit:
    """HybridMemoryHit：记忆端口：领域层只依赖这里的数据结构与抽象。"""
    memory: MemoryRecord
    score: float
    sources: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ConversationSummary:
    """ConversationSummary：记忆端口：领域层只依赖这里的数据结构与抽象。"""
    content: str
    token_count: int | None = None
    through_message_id: int | None = None


@dataclass(frozen=True, slots=True)
class TurnJob:
    """TurnJob：记忆端口：领域层只依赖这里的数据结构与抽象。"""
    id: int
    request_id: str | None
    scope: MemoryScope
    user_id: str
    user_message_id: int
    assistant_message_id: int
    attempts: int
    max_attempts: int


@dataclass(frozen=True, slots=True)
class LlmUsageRecord:
    """LlmUsageRecord：记忆端口：领域层只依赖这里的数据结构与抽象。"""
    request_id: str | None
    scope: MemoryScope
    stage: str
    model: str = ""
    prompt_tokens: int = 0
    completion_tokens: int = 0
    reasoning_tokens: int = 0
    total_tokens: int = 0
    latency_ms: int = 0
    success: bool = True
    error_type: str | None = None


class UsageLogStore(Protocol):
    """Retrieval and LLM observability writes."""

    async def log_retrieval(
        self,
        *,
        scope: MemoryScope,
        query_text: str,
        memory_ids: list[UUID],
        scores: dict[str, Any],
        injected_tokens: int,
        request_id: str | None = None,
    ) -> None: ...

    async def log_llm_usage(self, record: LlmUsageRecord) -> None: ...


class ConversationStore(Protocol):
    """Scoped conversation messages and rolling-summary persistence."""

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
    ) -> StoredMessage: ...

    async def recent_messages(
        self, scope: MemoryScope, limit: int = 8
    ) -> list[StoredMessage]: ...

    async def messages_after(
        self,
        scope: MemoryScope,
        after_message_id: int | None,
        limit: int = 30,
    ) -> list[StoredMessage]: ...

    async def get_messages_by_ids(
        self, scope: MemoryScope, message_ids: list[int]
    ) -> list[StoredMessage]: ...

    async def get_summary(self, scope: MemoryScope) -> str | None: ...

    async def get_summary_record(
        self, scope: MemoryScope
    ) -> ConversationSummary | None: ...

    async def upsert_summary(
        self,
        scope: MemoryScope,
        content: str,
        token_count: int | None = None,
        through_message_id: int | None = None,
    ) -> None: ...


class TurnJobStore(Protocol):
    """Background turn-job queue and state transitions."""

    async def enqueue_turn_job(
        self,
        *,
        scope: MemoryScope,
        user_id: str,
        user_message_id: int,
        assistant_message_id: int,
        request_id: str | None = None,
        max_attempts: int = 3,
    ) -> int | None: ...

    async def claim_turn_job(self) -> TurnJob | None: ...

    async def mark_turn_job_done(self, job_id: int) -> bool: ...

    async def fail_turn_job(
        self,
        job_id: int,
        error_type: str,
        retry_delay_seconds: int,
    ) -> str | None: ...

    async def requeue_processing_jobs(self) -> int: ...


class TurnJobProcessingStore(TurnJobStore, Protocol):
    """Turn queue plus the message lookup needed after a claim."""

    async def get_messages_by_ids(
        self, scope: MemoryScope, message_ids: list[int]
    ) -> list[StoredMessage]: ...


class MemoryQueryRepository(Protocol):
    """Scope-safe memory retrieval and maintenance projections."""

    async def find_exact_memory(
        self,
        scope: MemoryScope,
        content: str,
        *,
        subject_user_id: str | None = None,
        include_shared: bool = True,
    ) -> MemoryRecord | None: ...

    async def vector_search(
        self,
        scope: MemoryScope,
        embedding: list[float],
        limit: int = 20,
        embedding_model: str | None = None,
        subject_user_id: str | None = None,
        include_shared: bool = True,
    ) -> list[ScoredMemory]: ...

    async def keyword_search(
        self,
        scope: MemoryScope,
        keywords: list[str],
        limit: int = 20,
        subject_user_id: str | None = None,
        include_shared: bool = True,
    ) -> list[ScoredMemory]: ...

    async def list_memories(
        self,
        scope: MemoryScope,
        limit: int = 50,
        include_inactive: bool = False,
        subject_user_id: str | None = None,
    ) -> list[MemoryRecord]: ...

    async def get_memory(
        self, scope: MemoryScope, memory_id: UUID
    ) -> MemoryRecord | None: ...

    async def list_embedding_reindex_candidates(
        self,
        *,
        scope: MemoryScope | None,
        embedding_model: str | None,
        embedding_dimension: int | None,
        force: bool,
        limit: int,
    ) -> list[MemoryEmbeddingCandidate]: ...


class MemoryMutationRepository(Protocol):
    """Memory creation, maintenance and transactional deactivation writes."""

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
    ) -> MemoryRecord: ...

    async def update_memory_embedding(
        self,
        scope: MemoryScope,
        memory_id: UUID,
        embedding: list[float],
        embedding_model: str,
    ) -> bool: ...

    async def boost_memory(
        self,
        scope: MemoryScope,
        memory_id: UUID,
        *,
        confidence: float,
        importance: float,
        metadata: dict[str, Any] | None = None,
    ) -> bool: ...

    async def supersede_memory(
        self, scope: MemoryScope, memory_id: UUID, new_memory_id: UUID
    ) -> bool: ...

    async def update_memory_content(
        self,
        scope: MemoryScope,
        memory_id: UUID,
        content: str,
        *,
        embedding: list[float] | None = None,
        embedding_model: str | None = None,
        metadata_patch: dict[str, Any] | None = None,
    ) -> MemoryRecord | None: ...

    async def deactivate_memory(
        self, scope: MemoryScope, memory_id: UUID
    ) -> bool: ...

    async def forget_memories(
        self, scope: MemoryScope, subject_user_id: str | None = None
    ) -> int: ...


class MemoryStore(
    ConversationStore,
    UsageLogStore,
    TurnJobStore,
    MemoryQueryRepository,
    MemoryMutationRepository,
    Protocol,
):
    """Aggregate memory port; behavior is inherited from capability Protocols."""
    pass


class MemoryMaintenanceRepository(Protocol):
    """管理命令修改记忆与身份别名时使用的维护端口。"""

    async def get_memory(
        self, scope: MemoryScope, memory_id: UUID
    ) -> MemoryRecord | None: ...

    async def update_memory_content(
        self,
        scope: MemoryScope,
        memory_id: UUID,
        content: str,
        *,
        embedding: list[float] | None = None,
        embedding_model: str | None = None,
        metadata_patch: dict[str, Any] | None = None,
    ) -> MemoryRecord | None: ...

    async def update_memory_embedding(
        self,
        scope: MemoryScope,
        memory_id: UUID,
        embedding: list[float],
        embedding_model: str,
    ) -> bool: ...

    async def list_embedding_reindex_candidates(
        self,
        *,
        scope: MemoryScope | None,
        embedding_model: str | None,
        embedding_dimension: int | None,
        force: bool,
        limit: int,
    ) -> list[MemoryEmbeddingCandidate]: ...

    async def deactivate_memory(self, scope: MemoryScope, memory_id: UUID) -> bool: ...

    async def list_user_aliases(
        self,
        *,
        subject_user_id: str | None = None,
        q: str | None = None,
        limit: int = 100,
    ) -> list[dict[str, Any]]: ...

    async def upsert_user_alias(
        self, *, alias: str, subject_user_id: str, source: str = "manual"
    ) -> dict[str, Any]: ...

    async def deactivate_user_alias(
        self, *, alias: str, subject_user_id: str
    ) -> bool: ...


class MemoryCommandRepository(
    MemoryStore, MemoryMaintenanceRepository, Protocol
):
    """记忆命令兼容聚合端口；由能力端口组合而成。"""
