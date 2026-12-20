#!/usr/bin/env python3
# Inari · M2 图谱抽取：从本轮记忆抽取实体与关系，严格校验 JSON
# 文件：system/units/GraphUnit/extraction.py
# 版本：随 Inari 仓库统一管理
# 依赖：dataclasses, math, ports.llm, ports.memory, shared.json_parse, time, typing, uuid
# 联动：被 composition.runtime, scripts.backfill_graph, scripts.rebuild_graph_projection, tests.integration.test_graph_flow, tests.unit.test_graph, units.GraphUnit.service 导入
# 层级：L2 — 业务单元
"""M2 图谱抽取：从本轮记忆抽取实体与关系，严格校验 JSON。"""

from __future__ import annotations

from dataclasses import dataclass
import math
import time
from typing import Any, Sequence, cast
from uuid import UUID

from ports.llm import LlmClient, LlmMessage, LlmResponse
from ports.memory import MemoryRecord
from shared.json_parse import parse_json_object

ALLOWED_ENTITY_TYPES = {"Person", "Group", "Topic", "Project", "Event"}
ALLOWED_RELATION_TYPES = {
    "PREFERS",
    "OWNS",
    "LIVES_IN",
    "WORKS_AS",
    "MEMBER_OF",
    "PART_OF",
    "RELATES_TO",
    "CAUSED",
    "KNOWS",
    "LOCATED_IN",
}


def _json_object(value: object) -> dict[str, Any]:
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in cast(dict[object, Any], value).items()}


# ============================================================================
# 1. 主要实现
# ============================================================================
@dataclass(frozen=True, slots=True)
class RawGraphEntity:
    """RawGraphEntity：M2 图谱抽取：从本轮记忆抽取实体与关系，严格校验 JSON。"""
    key: str
    name: str
    entity_type: str
    aliases: tuple[str, ...] = ()
    confidence: float = 0.8


@dataclass(frozen=True, slots=True)
class RawGraphRelation:
    """RawGraphRelation：M2 图谱抽取：从本轮记忆抽取实体与关系，严格校验 JSON。"""
    source_key: str
    relation_type: str
    target_key: str
    confidence: float
    memory_id: UUID


@dataclass(frozen=True, slots=True)
class GraphExtractionResult:
    """GraphExtractionResult：M2 图谱抽取：从本轮记忆抽取实体与关系，严格校验 JSON。"""
    entities: tuple[RawGraphEntity, ...] = ()
    relations: tuple[RawGraphRelation, ...] = ()
    usage: LlmResponse | None = None
    latency_ms: int = 0


def _clamp(value: object, default: float) -> float:
    """_clamp：M2 图谱抽取：从本轮记忆抽取实体与关系，严格校验 JSON的内部辅助操作。

    Args:
        value: 参数。（object）
        default: 参数。（float）

    Returns:
        float。
    """
    try:
        number = float(value)  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return default
    if not math.isfinite(number):
        return default
    return min(1.0, max(0.0, number))


def _clean_text(value: object, max_chars: int = 80) -> str:
    """_clean_text：M2 图谱抽取：从本轮记忆抽取实体与关系，严格校验 JSON的内部辅助操作。

    Args:
        value: 参数。（object）
        max_chars: 参数。（int）

    Returns:
        str。
    """
    if not isinstance(value, str):
        return ""
    return " ".join(value.split()).strip()[:max_chars]


def _alias_list(value: object) -> tuple[str, ...]:
    """_alias_list：M2 图谱抽取：从本轮记忆抽取实体与关系，严格校验 JSON的内部辅助操作。

    Args:
        value: 参数。（object）

    Returns:
        tuple[str, ...]。
    """
    if not isinstance(value, list):
        return ()
    aliases: list[str] = []
    for raw in cast(list[object], value)[:10]:
        alias = _clean_text(raw)
        if alias and alias not in aliases:
            aliases.append(alias)
    return tuple(aliases)


class GraphExtractor:
    """GraphExtractor：M2 图谱抽取：从本轮记忆抽取实体与关系，严格校验 JSON。"""
    def __init__(self, llm: LlmClient, system_prompt: str) -> None:
        """初始化实例。"""
        self._llm = llm
        self._system_prompt = system_prompt

    async def extract(
        self, memories: Sequence[MemoryRecord]
    ) -> GraphExtractionResult:
        """extract：实现M2 图谱抽取：从本轮记忆抽取实体与关系，严格校验 JSON对应逻辑。

        Args:
            memories: 参数。（Sequence[MemoryRecord]）

        Returns:
            GraphExtractionResult。
        """
        memories = list(memories)
        if not memories:
            return GraphExtractionResult()
        memory_lines = "\n".join(
            f'<memory id="{memory.id}">{memory.content}</memory>'
            for memory in memories
        )
        prompt = f"<memories>\n{memory_lines}\n</memories>"
        messages = [
            LlmMessage(role="system", content=self._system_prompt),
            LlmMessage(role="user", content=prompt),
        ]
        started = time.perf_counter()
        response = await self._llm.chat(
            messages,
            model_role="utility",
            temperature=0.0,
            json_mode=True,
        )
        latency_ms = int((time.perf_counter() - started) * 1000)
        payload = parse_json_object(response.text)
        raw_entities = payload.get("entities")
        raw_relations = payload.get("relations")

        entities: dict[str, RawGraphEntity] = {}
        if isinstance(raw_entities, list):
            for raw_value in cast(list[object], raw_entities)[:30]:
                raw = _json_object(raw_value)
                key = _clean_text(raw.get("key"), 60)
                name = _clean_text(raw.get("name"))
                if not key or not name or key in entities:
                    continue
                entity_type = _clean_text(raw.get("type")) or "Topic"
                if entity_type not in ALLOWED_ENTITY_TYPES:
                    entity_type = "Topic"
                entities[key] = RawGraphEntity(
                    key=key,
                    name=name,
                    entity_type=entity_type,
                    aliases=_alias_list(raw.get("aliases")),
                    confidence=_clamp(raw.get("confidence"), 0.8),
                )

        relation_rows = (
            cast(list[object], raw_relations)
            if isinstance(raw_relations, list)
            else []
        )
        if any(
            (str(_json_object(row).get("source") or "").strip() == "user"
             or str(_json_object(row).get("target") or "").strip() == "user")
            for row in relation_rows
        ):
            entities.setdefault(
                "user",
                RawGraphEntity(
                    key="user",
                    name="用户",
                    entity_type="Person",
                    aliases=("用户", "我"),
                    confidence=0.95,
                ),
            )

        allowed_memory_ids = {memory.id for memory in memories}
        first_memory_id = memories[0].id
        relations: list[RawGraphRelation] = []
        seen: set[tuple[str, str, str, UUID]] = set()
        for raw_value in relation_rows[:50]:
            raw = _json_object(raw_value)
            source = _clean_text(raw.get("source"), 60)
            target = _clean_text(raw.get("target"), 60)
            if source not in entities or target not in entities or source == target:
                continue
            relation_type = (_clean_text(raw.get("type"), 40) or "RELATES_TO").upper()
            if relation_type not in ALLOWED_RELATION_TYPES:
                relation_type = "RELATES_TO"
            raw_memory_id = str(raw.get("memory_id") or "").strip()
            try:
                memory_id = UUID(raw_memory_id)
            except (ValueError, TypeError, AttributeError):
                memory_id = None
            if memory_id not in allowed_memory_ids:
                if len(memories) != 1:
                    continue
                memory_id = first_memory_id
            assert memory_id is not None
            dedupe_key = (source, relation_type, target, memory_id)
            if dedupe_key in seen:
                continue
            seen.add(dedupe_key)
            relations.append(
                RawGraphRelation(
                    source_key=source,
                    relation_type=relation_type,
                    target_key=target,
                    confidence=_clamp(raw.get("confidence"), 0.7),
                    memory_id=memory_id,
                )
            )

        return GraphExtractionResult(
            entities=tuple(entities.values()),
            relations=tuple(relations),
            usage=response,
            latency_ms=latency_ms,
        )
