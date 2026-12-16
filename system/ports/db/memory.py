"""记忆端口：领域层只依赖这里的数据结构与抽象。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Any, Literal, Protocol
from uuid import UUID

ScopeType = Literal["group", "private"]


@dataclass(frozen=True, slots=True)
class MemoryScope:
    type: ScopeType
    id: str

    def __post_init__(self) -> None:
        if self.type not in ("group", "private"):
            raise ValueError("scope type must be 'group' or 'private'")
        if not isinstance(self.id, str) or not self.id.strip():
            raise ValueError("scope id must be non-empty")

    @classmethod
    def parse(cls, raw: str) -> "MemoryScope":
        prefix, sep, value = raw.partition(":")
        if not sep or prefix not in ("group", "private") or not value.strip():
            raise ValueError("scope must look like 'group:<id>' or 'private:<id>'")
        return cls(type=prefix, id=value.strip())  # type: ignore[arg-type]

    def __str__(self) -> str:
        return f"{self.type}:{self.id}"


@dataclass(frozen=True, slots=True)
class StoredMessage:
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
class ScoredMemory:
    memory: MemoryRecord
    score: float


@dataclass(frozen=True, slots=True)
class HybridMemoryHit:
    memory: MemoryRecord
    score: float
    sources: tuple[str, ...]


@dataclass(frozen=True, slots=True)
class ConversationSummary:
    content: str
    token_count: int | None = None
    through_message_id: int | None = None


@dataclass(frozen=True, slots=True)
class TurnJob:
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


class MemoryStore(Protocol):
    """消息与记忆的持久化/检索抽象。所有方法必须带 scope。"""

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

    async def find_exact_memory(
        self, scope: MemoryScope, content: str
    ) -> MemoryRecord | None: ...

    async def vector_search(
        self,
        scope: MemoryScope,
        embedding: list[float],
        limit: int = 20,
        embedding_model: str | None = None,
    ) -> list[ScoredMemory]: ...

    async def keyword_search(
        self,
        scope: MemoryScope,
        keywords: list[str],
        limit: int = 20,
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
        self,
        scope: MemoryScope,
        memory_id: UUID,
        new_memory_id: UUID,
    ) -> bool: ...

    async def deactivate_memory(self, scope: MemoryScope, memory_id: UUID) -> bool: ...

    async def forget_memories(
        self, scope: MemoryScope, subject_user_id: str | None = None
    ) -> int: ...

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
