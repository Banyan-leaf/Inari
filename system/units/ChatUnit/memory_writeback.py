#!/usr/bin/env python3
# Inari · 后台记忆写回：抽取、向量化、复用、替代与图谱入队
# 文件：system/units/ChatUnit/memory_writeback.py
# 版本：随 Inari 仓库统一管理
# 依赖：ports.embedding, ports.graph, ports.memory, shared.observability, units.LlmUnit.service, units.MemoryUnit.extraction
# 联动：被 units.ChatUnit.service 导入
# 层级：L2 — 业务单元
"""后台记忆写回：抽取、向量化、复用、替代与图谱入队。"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
import logging
import time
from typing import Protocol

from core.memory_policy import (
    candidate_subject_user_id,
    decide_existing_memory,
    stored_subject_user_id,
    supersession_targets,
)
from ports.embedding import EmbeddingProvider
from ports.graph import GraphContextProvider
from ports.memory import MemoryRecord, MemoryScope, MemoryStore, StoredMessage, TurnJob
from shared.observability import emit_event
from units.LlmUnit.service import LlmService
from units.MemoryUnit.extraction import (
    ExtractedMemory,
    ExtractionResult,
    MemoryExtractor,
    is_explicit_remember,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True, slots=True)
class MemoryWritebackResult:
    """一次后台写回产生的可观测计数和图谱候选。"""

    records: tuple[MemoryRecord, ...]
    stored: int = 0
    updated_embedding: int = 0
    superseded: int = 0


@dataclass(frozen=True, slots=True)
class _PersistedItem:
    record: MemoryRecord
    stored: bool
    embedding_updated: bool
    superseded: int


class MemoryCandidateProvider(Protocol):
    """记忆抽取前查询潜在冲突项的最小能力。"""

    async def candidate_memories(
        self,
        scope: MemoryScope,
        user_text: str,
        *,
        subject_user_id: str | None = None,
    ) -> list[MemoryRecord]: ...


class MemoryWritebackService:
    """把已持久化的完整回合转换为长期记忆及图谱任务。"""

    def __init__(
        self,
        *,
        store: MemoryStore,
        candidate_provider: MemoryCandidateProvider,
        extractor: MemoryExtractor,
        llm_unit: LlmService,
        embedding_provider: EmbeddingProvider | None = None,
        graph_service: GraphContextProvider | None = None,
    ) -> None:
        self._store = store
        self._candidate_provider = candidate_provider
        self._extractor = extractor
        self._llm_unit = llm_unit
        self._embedding_provider = embedding_provider
        self._graph_service = graph_service

    async def write(
        self,
        job: TurnJob,
        user_message: StoredMessage,
        assistant_message: StoredMessage,
    ) -> None:
        """抽取并写入一个回合产生的长期记忆。"""

        subject_user_id = candidate_subject_user_id(job.scope.type, job.user_id)
        existing_candidates = await self._candidate_provider.candidate_memories(
            job.scope,
            user_message.content,
            subject_user_id=subject_user_id,
        )
        explicit = is_explicit_remember(user_message.content)
        extraction = await self._extract(
            job,
            user_message,
            assistant_message,
            existing_candidates,
            explicit=explicit,
        )
        embeddings = await self._embed_items(
            [item.content for item in extraction.memories]
        )
        result = await self._persist_items(
            job,
            user_message,
            assistant_message,
            extraction.memories,
            embeddings,
            explicit=explicit,
            subject_user_id=subject_user_id,
        )
        if result.stored or result.updated_embedding or result.superseded:
            logger.info(
                "memory extraction stored=%d updated_embedding=%d superseded=%d for %s",
                result.stored,
                result.updated_embedding,
                result.superseded,
                job.scope,
            )
        emit_event(
            "memory.extract",
            request_id=job.request_id,
            scope=str(job.scope),
            stored=result.stored,
            updated_embedding=result.updated_embedding,
            superseded=result.superseded,
            explicit=explicit,
        )
        if self._graph_service is not None and result.records:
            await self._graph_service.enqueue_memories(
                scope=job.scope,
                user_id=job.user_id,
                memories=result.records,
                request_id=job.request_id,
            )

    async def _extract(
        self,
        job: TurnJob,
        user_message: StoredMessage,
        assistant_message: StoredMessage,
        existing_candidates: Sequence[MemoryRecord],
        *,
        explicit: bool,
    ) -> ExtractionResult:
        started = time.perf_counter()
        try:
            result = await self._extractor.extract(
                scope=job.scope,
                user_id=job.user_id,
                user_text=user_message.content,
                assistant_text=assistant_message.content,
                existing_memories=existing_candidates,
                explicit=explicit,
            )
        except Exception as exc:  # noqa: BLE001 - job queue owns retry policy
            latency_ms = int((time.perf_counter() - started) * 1000)
            await self._llm_unit.log_usage(
                job.request_id,
                job.scope,
                "extract",
                None,
                latency_ms,
                success=False,
                error_type=type(exc).__name__,
            )
            raise
        await self._llm_unit.log_usage(
            job.request_id,
            job.scope,
            "extract",
            result.usage,
            result.latency_ms,
        )
        return result

    async def _persist_items(
        self,
        job: TurnJob,
        user_message: StoredMessage,
        assistant_message: StoredMessage,
        items: Sequence[ExtractedMemory],
        embeddings: Sequence[list[float] | None],
        *,
        explicit: bool,
        subject_user_id: str | None,
    ) -> MemoryWritebackResult:
        persisted: list[_PersistedItem] = []
        for item, embedding in zip(items, embeddings):
            persisted.append(
                await self._persist_item(
                    job,
                    user_message,
                    assistant_message,
                    item,
                    embedding,
                    explicit=explicit,
                    subject_user_id=subject_user_id,
                )
            )
        return MemoryWritebackResult(
            records=tuple(item.record for item in persisted),
            stored=sum(item.stored for item in persisted),
            updated_embedding=sum(item.embedding_updated for item in persisted),
            superseded=sum(item.superseded for item in persisted),
        )

    async def _persist_item(
        self,
        job: TurnJob,
        user_message: StoredMessage,
        assistant_message: StoredMessage,
        item: ExtractedMemory,
        embedding: list[float] | None,
        *,
        explicit: bool,
        subject_user_id: str | None,
    ) -> _PersistedItem:
        existing = await self._store.find_exact_memory(
            job.scope,
            item.content,
            subject_user_id=subject_user_id,
        )
        stored = existing is None
        embedding_updated = False
        if existing is not None:
            record = existing
            action = decide_existing_memory(
                explicit=explicit,
                has_new_embedding=embedding is not None,
                existing_embedding_dim=existing.embedding_dim,
            )
            if action.boost:
                await self._store.boost_memory(
                    job.scope,
                    existing.id,
                    confidence=item.confidence,
                    importance=item.importance,
                    metadata={"explicit": True},
                )
            if (
                action.update_embedding
                and embedding is not None
                and self._embedding_provider is not None
            ):
                embedding_updated = await self._store.update_memory_embedding(
                    job.scope,
                    existing.id,
                    embedding,
                    self._embedding_provider.model,
                )
        else:
            record = await self._store.add_memory(
                scope=job.scope,
                content=item.content,
                kind=item.kind,
                subject_user_id=stored_subject_user_id(
                    job.scope.type,
                    job.user_id,
                    shared=item.shared,
                ),
                importance=item.importance,
                confidence=item.confidence,
                embedding=embedding,
                embedding_model=(
                    self._embedding_provider.model
                    if embedding is not None and self._embedding_provider is not None
                    else None
                ),
                source_message_ids=[user_message.id, assistant_message.id],
                metadata={
                    "extracted": "llm",
                    "explicit": item.explicit,
                    "shared": bool(item.shared),
                    "supersedes": [str(memory_id) for memory_id in item.supersedes],
                },
                reasoning_content=item.reasoning_content,
            )
        superseded = 0
        for old_id in supersession_targets(item.supersedes, record.id):
            if await self._store.supersede_memory(job.scope, old_id, record.id):
                superseded += 1
        return _PersistedItem(record, stored, embedding_updated, superseded)

    async def _embed_items(self, contents: list[str]) -> list[list[float] | None]:
        embeddings: list[list[float] | None] = [None for _ in contents]
        if not contents or self._embedding_provider is None:
            return embeddings
        try:
            vectors = await self._embedding_provider.embed(contents)
            if len(vectors) == len(contents):
                return list(vectors)
            logger.warning("memory embedding count mismatch; storing without vectors")
        except Exception as exc:  # noqa: BLE001 - keyword path remains available
            logger.warning(
                "memory embedding failed; storing without vectors: %s",
                type(exc).__name__,
            )
        return embeddings
