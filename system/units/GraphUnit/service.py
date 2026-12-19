#!/usr/bin/env python3
# Inari · M2 图谱编排：独立抽取队列、outbox 同步 worker、自动恢复与图检索
# 文件：system/units/GraphUnit/service.py
# 版本：随 Inari 仓库统一管理
# 依赖：asyncio, core.context.graph_builder, logging, ports.graph, ports.llm, ports.memory, shared.graph_settings, time, typing, units.GraphUnit.extraction, units.MemoryUnit.retrieval, uuid
# 联动：被 composition.runtime, scripts.backfill_graph, scripts.rebuild_graph_projection, tests.integration.test_graph_flow 导入
# 层级：L2 — 业务单元
"""M2 图谱编排：独立抽取队列、outbox 同步 worker、自动恢复与图检索。"""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Sequence
from uuid import UUID

from core.context.graph_builder import GraphContextBuilder
from ports.graph import (
    GraphContextProvider,
    GraphEntityCandidate,
    GraphExtractJob,
    GraphMemoryLink,
    GraphRelationCandidate,
    GraphRepository,
    GraphStore,
)
from ports.llm import LlmResponse
from ports.memory import (
    LlmUsageRecord,
    MemoryRecord,
    MemoryScope,
    MemoryStore,
)
from shared.graph_settings import GraphSettings
from units.GraphUnit.extraction import GraphExtractor, GraphExtractionResult
from units.MemoryUnit.retrieval import extract_keywords

logger = logging.getLogger(__name__)


# ============================================================================
# 1. 主要实现
# ============================================================================
class GraphService(GraphContextProvider):
    """GraphService：M2 图谱编排：独立抽取队列、outbox 同步 worker、自动恢复与图检索。"""
    def __init__(
        self,
        *,
        repository: GraphRepository,
        graph_store: GraphStore,
        memory_store: MemoryStore,
        extractor: GraphExtractor,
        context_builder: GraphContextBuilder,
        settings: GraphSettings,
    ) -> None:
        """初始化实例。"""
        self._repository = repository
        self._graph_store = graph_store
        self._memory_store = memory_store
        self._extractor = extractor
        self._context_builder = context_builder
        self._settings = settings
        self._schema_ready = False
        self._next_connect_attempt = 0.0
        self._next_health_check = 0.0

    async def ensure_ready(self) -> bool:
        """检查 Neo4j 连接并初始化 schema；断线期间按间隔重试。"""

        now = time.monotonic()
        if self._schema_ready:
            if now < self._next_health_check:
                return True
            try:
                await self._graph_store.ping()
            except Exception as exc:  # noqa: BLE001 - driver reconnects later
                self._schema_ready = False
                self._next_connect_attempt = (
                    now + self._settings.reconnect_interval_seconds
                )
                logger.warning(
                    "Neo4j health check failed; graph sync/retrieval paused: %s",
                    type(exc).__name__,
                )
                return False
            self._next_health_check = now + self._settings.reconnect_interval_seconds
            return True

        if now < self._next_connect_attempt:
            return False
        try:
            await self._graph_store.ensure_schema()
        except Exception as exc:  # noqa: BLE001 - retry after reconnect interval
            self._next_connect_attempt = (
                now + self._settings.reconnect_interval_seconds
            )
            logger.warning(
                "Neo4j unavailable; graph paused until reconnect: %s",
                type(exc).__name__,
            )
            return False
        self._schema_ready = True
        self._next_health_check = now + self._settings.reconnect_interval_seconds
        logger.info("Neo4j graph connection ready")
        try:
            requeued = await self._repository.requeue_failed_graph_outbox()
            if requeued:
                logger.info(
                    "Requeued {} failed graph outbox job(s) after Neo4j recovery",
                    requeued,
                )
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "Failed to requeue graph outbox after recovery: %s",
                type(exc).__name__,
            )
        return True

    async def enqueue_memories(
        self,
        *,
        scope: MemoryScope,
        user_id: str,
        memories: Sequence[MemoryRecord],
        request_id: str | None = None,
    ) -> None:
        """enqueue_memories：实现M2 图谱编排：独立抽取队列、outbox 同步 worker、自动恢复与图检索对应逻辑。

        Args:
            scope: 记忆作用域。（MemoryScope）
            user_id: QQ 用户 ID。（str）
            memories: 参数。（Sequence[MemoryRecord]）
            request_id: 参数。（str | None）

        Returns:
            None。
        """
        if not self._settings.enabled or not memories:
            return
        active = [memory for memory in memories if memory.is_active]
        if not active:
            return
        await self._repository.enqueue_graph_extraction(
            scope=scope,
            user_id=user_id,
            memory_ids=[memory.id for memory in active],
            request_id=request_id,
            max_attempts=self._settings.extract_max_attempts,
        )

    async def _log_extraction_usage(
        self,
        job: GraphExtractJob,
        response: LlmResponse | None,
        latency_ms: int,
        *,
        success: bool = True,
        error_type: str | None = None,
    ) -> None:
        """_log_extraction_usage：M2 图谱编排：独立抽取队列、outbox 同步 worker、自动恢复与图检索的内部辅助操作。

        Args:
            job: 参数。（GraphExtractJob）
            response: 模型响应。（LlmResponse | None）
            latency_ms: 参数。（int）
            success: 参数。（bool）
            error_type: 参数。（str | None）

        Returns:
            None。
        """
        record = LlmUsageRecord(
            request_id=job.request_id,
            scope=job.scope,
            stage="graph_extract",
            model=response.model if response is not None else "",
            prompt_tokens=response.prompt_tokens if response is not None else 0,
            completion_tokens=(
                response.completion_tokens if response is not None else 0
            ),
            reasoning_tokens=(
                response.reasoning_tokens if response is not None else 0
            ),
            total_tokens=response.total_tokens if response is not None else 0,
            latency_ms=latency_ms,
            success=success,
            error_type=error_type,
        )
        try:
            await self._memory_store.log_llm_usage(record)
        except Exception as exc:  # noqa: BLE001
            logger.warning(
                "graph extraction usage logging failed: %s", type(exc).__name__
            )

    async def run_pending_extractions(self, limit: int = 5) -> int:
        """run_pending_extractions：实现M2 图谱编排：独立抽取队列、outbox 同步 worker、自动恢复与图检索对应逻辑。

        Args:
            limit: 参数。（int）

        Returns:
            int。
        """
        processed = 0
        for _ in range(max(0, limit)):
            job = await self._repository.claim_graph_extract_job()
            if job is None:
                break
            processed += 1
            started = time.perf_counter()
            result: GraphExtractionResult | None = None
            try:
                memory = await self._memory_store.get_memory(
                    job.scope, job.memory_id
                )
                if memory is not None:
                    result = await self._extractor.extract([memory])
                    await self._save_result(
                        scope=job.scope,
                        user_id=job.user_id,
                        memories=[memory],
                        result=result,
                    )
                    await self._log_extraction_usage(
                        job, result.usage, result.latency_ms, success=True
                    )
                await self._repository.mark_graph_extract_job_done(job.id)
            except Exception as exc:  # noqa: BLE001 - independent extraction retry
                latency_ms = int((time.perf_counter() - started) * 1000)
                await self._log_extraction_usage(
                    job,
                    result.usage if result is not None else None,
                    latency_ms,
                    success=False,
                    error_type=type(exc).__name__,
                )
                logger.warning(
                    "graph extract job %d failed (%s) attempts=%d/%d",
                    job.id,
                    type(exc).__name__,
                    job.attempts + 1,
                    job.max_attempts,
                )
                base = self._settings.extract_retry_base_seconds
                delay = min(base * (2 ** job.attempts), 600) if base > 0 else 0
                try:
                    await self._repository.fail_graph_extract_job(
                        job.id, type(exc).__name__, delay
                    )
                except Exception as mark_exc:  # noqa: BLE001
                    logger.warning(
                        "graph extract job failure record failed: %s",
                        type(mark_exc).__name__,
                    )
        return processed

    async def _save_result(
        self,
        *,
        scope: MemoryScope,
        user_id: str,
        memories: Sequence[MemoryRecord],
        result: GraphExtractionResult,
    ) -> None:
        """_save_result：M2 图谱编排：独立抽取队列、outbox 同步 worker、自动恢复与图检索的内部辅助操作。

        Args:
            scope: 记忆作用域。（MemoryScope）
            user_id: QQ 用户 ID。（str）
            memories: 参数。（Sequence[MemoryRecord]）
            result: 执行结果。（GraphExtractionResult）

        Returns:
            None。
        """
        memory_by_id = {memory.id: memory for memory in memories}
        subjects = {memory.subject_user_id for memory in memories}
        subject_user_id = next(iter(subjects)) if len(subjects) == 1 else None
        entities: list[GraphEntityCandidate] = []
        entity_by_key: dict[str, GraphEntityCandidate] = {}
        for raw in result.entities:
            if raw.key == "user":
                if subject_user_id is not None:
                    candidate = GraphEntityCandidate(
                        key="user",
                        entity_type="Person",
                        name=f"用户{subject_user_id}",
                        aliases=tuple(dict.fromkeys(("用户", "我", *raw.aliases))),
                        properties={
                            "user_id": str(subject_user_id),
                            "display_name": "用户",
                        },
                        confidence=0.95,
                        match_aliases=False,
                    )
                else:
                    candidate = GraphEntityCandidate(
                        key="user",
                        entity_type="Person",
                        name="用户",
                        aliases=tuple(dict.fromkeys(("用户", "我", *raw.aliases))),
                        properties={"display_name": "用户"},
                        confidence=0.95,
                        match_aliases=False,
                    )
            else:
                candidate = GraphEntityCandidate(
                    key=raw.key,
                    entity_type=raw.entity_type,
                    name=raw.name,
                    aliases=raw.aliases,
                    confidence=raw.confidence,
                )
            if candidate.key not in entity_by_key:
                entity_by_key[candidate.key] = candidate
                entities.append(candidate)

        relations: list[GraphRelationCandidate] = []
        links: list[GraphMemoryLink] = []
        seen_links: set[tuple[str, UUID]] = set()

        def add_link(entity_key: str, memory_id: UUID, confidence: float) -> None:
            link_key = (entity_key, memory_id)
            if link_key in seen_links or entity_key not in entity_by_key:
                return
            seen_links.add(link_key)
            links.append(
                GraphMemoryLink(
                    entity_key=entity_key,
                    memory_id=memory_id,
                    confidence=confidence,
                )
            )

        for raw in result.relations:
            if raw.source_key not in entity_by_key or raw.target_key not in entity_by_key:
                continue
            if raw.memory_id not in memory_by_id:
                continue
            is_active = raw.confidence >= self._settings.min_relation_confidence
            relations.append(
                GraphRelationCandidate(
                    source_key=raw.source_key,
                    relation_type=raw.relation_type,
                    target_key=raw.target_key,
                    confidence=raw.confidence,
                    memory_id=raw.memory_id,
                    is_active=is_active,
                )
            )
            add_link(raw.source_key, raw.memory_id, raw.confidence)
            add_link(raw.target_key, raw.memory_id, raw.confidence)

        for candidate in entities:
            if candidate.key == "user":
                for memory in memories:
                    add_link(candidate.key, memory.id, 0.9)
                continue
            if any(key == candidate.key for key, _ in seen_links):
                continue
            names = [name.lower() for name in (candidate.name, *candidate.aliases) if name]
            matched = False
            for memory in memories:
                content = memory.content.lower()
                if any(name in content for name in names):
                    add_link(candidate.key, memory.id, candidate.confidence)
                    matched = True
            if not matched and len(memories) == 1:
                add_link(candidate.key, memories[0].id, candidate.confidence)

        await self._repository.save_graph(
            scope=scope,
            entities=entities,
            relations=relations,
            links=links,
            memory_ids=[memory.id for memory in memories],
            subject_user_id=subject_user_id,
        )
        logger.info(
            "graph saved scope=%s memories=%d entities=%d relations=%d",
            scope,
            len(memories),
            len(entities),
            len(relations),
        )

    async def rebuild_memory(self, scope: MemoryScope, memory_id: UUID) -> bool:
        """内容修正后清除旧图关联、重新抽取该记忆并同步 Neo4j 投影。"""

        if not self._settings.enabled:
            return False
        reset = await self._repository.reset_memory_graph(
            scope, memory_id, max_attempts=self._settings.extract_max_attempts
        )
        if reset:
            await self.run_pending(limit=5)
        return bool(reset)

    async def retrieve_block(
        self,
        scope: MemoryScope,
        user_id: str,
        query_text: str,
        keywords: Sequence[str] | None = None,
    ) -> str:
        """retrieve_block：实现M2 图谱编排：独立抽取队列、outbox 同步 worker、自动恢复与图检索对应逻辑。

        Args:
            scope: 记忆作用域。（MemoryScope）
            user_id: QQ 用户 ID。（str）
            query_text: 参数。（str）
            keywords: 参数。（Sequence[str] | None）

        Returns:
            str。
        """
        if not self._settings.enabled or not self._schema_ready:
            return ""
        try:
            terms: list[str] = []
            for term in (* (keywords or ()), *extract_keywords(query_text)):
                clean = " ".join(str(term).split()).strip().lower()
                if clean and clean not in terms:
                    terms.append(clean)
            subject_user_id = user_id if scope.type == "group" else None
            seeds = await self._repository.search_seed_entities(
                scope,
                user_id,
                terms,
                limit=self._settings.max_seed_entities,
                subject_user_id=subject_user_id,
            )
            if not seeds:
                return ""
            triples = await asyncio.wait_for(
                self._graph_store.query_neighbors(
                    scope,
                    seeds,
                    max_hops=self._settings.max_hops,
                    max_edges=self._settings.max_edges,
                    subject_user_id=subject_user_id,
                ),
                timeout=self._settings.query_timeout_seconds,
            )
        except asyncio.TimeoutError:
            logger.warning("graph retrieval timed out for scope=%s", scope)
            return ""
        except Exception as exc:  # noqa: BLE001 - graph failure degrades to memory path
            logger.warning("graph retrieval failed: %s", type(exc).__name__)
            return ""
        return self._context_builder.build(
            triples, max_edges=self._settings.max_edges
        )

    async def run_pending_outbox(self, limit: int = 5) -> int:
        """run_pending_outbox：实现M2 图谱编排：独立抽取队列、outbox 同步 worker、自动恢复与图检索对应逻辑。

        Args:
            limit: 参数。（int）

        Returns:
            int。
        """
        if not await self.ensure_ready():
            return 0
        processed = 0
        for _ in range(max(0, limit)):
            job = await self._repository.claim_graph_outbox()
            if job is None:
                break
            processed += 1
            try:
                data = await self._repository.get_memory_graph_data(
                    job.scope, job.memory_id
                )
                await self._graph_store.sync_memory(
                    scope=job.scope,
                    memory_id=job.memory_id,
                    memory_active=data.memory_active,
                    entities=data.entities,
                    relations=data.relations,
                    about_entity_ids=data.about_entity_ids,
                )
            except Exception as exc:  # noqa: BLE001 - outbox retry
                logger.warning(
                    "graph outbox %d failed (%s) attempts=%d/%d",
                    job.id,
                    type(exc).__name__,
                    job.attempts + 1,
                    job.max_attempts,
                )
                base = self._settings.outbox_retry_base_seconds
                delay = min(base * (2 ** job.attempts), 600) if base > 0 else 0
                try:
                    await self._repository.fail_graph_outbox(
                        job.id, type(exc).__name__, delay
                    )
                except Exception as mark_exc:  # noqa: BLE001
                    logger.warning(
                        "graph outbox failure record failed: %s",
                        type(mark_exc).__name__,
                    )
            else:
                try:
                    await self._repository.mark_graph_outbox_done(job.id)
                except Exception as mark_exc:  # noqa: BLE001
                    logger.warning(
                        "graph outbox done mark failed: %s", type(mark_exc).__name__
                    )
        return processed

    async def run_pending(self, limit: int = 5) -> int:
        """run_pending：实现M2 图谱编排：独立抽取队列、outbox 同步 worker、自动恢复与图检索对应逻辑。

        Args:
            limit: 参数。（int）

        Returns:
            int。
        """
        processed = await self.run_pending_extractions(limit=limit)
        processed += await self.run_pending_outbox(limit=limit)
        return processed

    async def wait_for_background_tasks(self, timeout: float | None = None) -> int:
        """wait_for_background_tasks：实现M2 图谱编排：独立抽取队列、outbox 同步 worker、自动恢复与图检索对应逻辑。

        Args:
            timeout: 参数。（float | None）

        Returns:
            int。
        """
        async def _drain() -> int:
            total = 0
            while True:
                processed = await self.run_pending(limit=20)
                total += processed
                if processed == 0:
                    return total

        if timeout is None:
            return await _drain()
        return await asyncio.wait_for(_drain(), timeout)

    async def aclose(self) -> None:
        """aclose：实现M2 图谱编排：独立抽取队列、outbox 同步 worker、自动恢复与图检索对应逻辑。

        Returns:
            None。
        """
        await self._graph_store.close()
