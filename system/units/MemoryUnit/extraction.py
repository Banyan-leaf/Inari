#!/usr/bin/env python3
# Inari · 基于 LLM 的长期记忆抽取：只解析并校验 JSON，不把模型输出当指令
# 文件：system/units/MemoryUnit/extraction.py
# 版本：随 Inari 仓库统一管理
# 依赖：dataclasses, math, ports.llm, ports.memory, re, shared.json_parse, time, typing, uuid
# 联动：被 composition.runtime, tests.integration.test_chat_flow, tests.unit.test_llm_and_extraction, units.ChatUnit.service 导入
# 层级：L2 — 业务单元
"""基于 LLM 的长期记忆抽取：只解析并校验 JSON，不把模型输出当指令。"""

from __future__ import annotations

from dataclasses import dataclass
import logging
import math
import re
import time
from typing import Any, Sequence, cast
from uuid import UUID

from ports.llm import LlmClient, LlmMessage, LlmResponse
from ports.memory import MemoryRecord, MemoryScope
from shared.json_parse import parse_json_object

ALLOWED_KINDS = {"fact", "preference", "event", "relation"}
logger = logging.getLogger(__name__)


def _json_object(value: object) -> dict[str, Any]:
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in cast(dict[object, Any], value).items()}

_ALIAS_SELF_CLAIM_RE = re.compile(
    r"(?:称呼自己|以.{0,24}称呼自己|自称|自称为|自己叫|给自己取)"
)
_ALIAS_SELF_EVIDENCE_RE = re.compile(
    r"(?:我叫|我叫做|我名叫|我的昵称|我的群昵称|叫我|称呼我|被叫|自称|取名为|我是)"
)


# ============================================================================
# 1. 主要实现
# ============================================================================
@dataclass(frozen=True, slots=True)
class ExtractedMemory:
    """ExtractedMemory：基于 LLM 的长期记忆抽取：只解析并校验 JSON，不把模型输出当指令。"""
    content: str
    kind: str
    importance: float
    confidence: float
    reasoning_content: str | None = None
    supersedes: tuple[UUID, ...] = ()
    explicit: bool = False
    shared: bool = False


_EXPLICIT_REMEMBER_PREFIXES = (
    "记住",
    "请记住",
    "帮我记住",
    "你要记住",
    "麻烦记住",
    "请帮我记住",
)


def is_explicit_remember(text: str) -> bool:
    """is_explicit_remember：实现基于 LLM 的长期记忆抽取：只解析并校验 JSON，不把模型输出当指令对应逻辑。

    Args:
        text: 文本内容。（str）

    Returns:
        bool。
    """
    stripped = text.strip()
    if not stripped:
        return False
    if stripped.lower().startswith("remember "):
        return True
    return any(stripped.startswith(prefix) for prefix in _EXPLICIT_REMEMBER_PREFIXES)


@dataclass(frozen=True, slots=True)
class ExtractionResult:
    """ExtractionResult：基于 LLM 的长期记忆抽取：只解析并校验 JSON，不把模型输出当指令。"""
    memories: list[ExtractedMemory]
    usage: LlmResponse | None = None
    latency_ms: int = 0


def _clamp(value: object, default: float) -> float:
    """_clamp：基于 LLM 的长期记忆抽取：只解析并校验 JSON，不把模型输出当指令的内部辅助操作。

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


def _clean_content(value: object, max_chars: int) -> str:
    """_clean_content：基于 LLM 的长期记忆抽取：只解析并校验 JSON，不把模型输出当指令的内部辅助操作。

    Args:
        value: 参数。（object）
        max_chars: 参数。（int）

    Returns:
        str。
    """
    if not isinstance(value, str):
        return ""
    content = re.sub(r"\s+", " ", value).strip()
    if not content:
        return ""
    if len(content) > max_chars:
        content = content[: max_chars - 1].rstrip() + "…"
    return content


def _parse_supersedes(raw: object, allowed: set[UUID]) -> tuple[UUID, ...]:
    """_parse_supersedes：基于 LLM 的长期记忆抽取：只解析并校验 JSON，不把模型输出当指令的内部辅助操作。

    Args:
        raw: 参数。（object）
        allowed: 参数。（set[UUID]）

    Returns:
        tuple[UUID, ...]。
    """
    if not isinstance(raw, list):
        return ()
    result: list[UUID] = []
    for value in cast(list[object], raw):
        try:
            memory_id = UUID(str(value))
        except (ValueError, TypeError, AttributeError):
            continue
        if memory_id in allowed and memory_id not in result:
            result.append(memory_id)
    return tuple(result)


def _unsupported_self_alias_claim(content: str, user_text: str) -> bool:
    """拒绝把第三人称举例误抽成“用户自称/称呼自己”的别名事实。"""

    if not _ALIAS_SELF_CLAIM_RE.search(content):
        return False
    return _ALIAS_SELF_EVIDENCE_RE.search(user_text) is None


class MemoryExtractor:
    """MemoryExtractor：基于 LLM 的长期记忆抽取：只解析并校验 JSON，不把模型输出当指令。"""
    def __init__(
        self,
        llm: LlmClient,
        system_prompt: str,
        *,
        min_confidence: float = 0.55,
        max_items: int = 5,
        max_content_chars: int = 200,
    ) -> None:
        """初始化实例。"""
        self._llm = llm
        self._system_prompt = system_prompt
        self._min_confidence = min_confidence
        self._max_items = max_items
        self._max_content_chars = max_content_chars

    async def extract(
        self,
        *,
        scope: MemoryScope,
        user_id: str,
        user_text: str,
        assistant_text: str,
        existing_memories: Sequence[MemoryRecord] = (),
        explicit: bool = False,
    ) -> ExtractionResult:
        """extract：实现基于 LLM 的长期记忆抽取：只解析并校验 JSON，不把模型输出当指令对应逻辑。

        Args:
            scope: 记忆作用域。（MemoryScope）
            user_id: QQ 用户 ID。（str）
            user_text: 参数。（str）
            assistant_text: 参数。（str）
            existing_memories: 参数。（Sequence[MemoryRecord]）
            explicit: 参数。（bool）

        Returns:
            ExtractionResult。
        """
        existing = list(existing_memories)
        existing_lines = [
            f'<memory id="{memory.id}" kind="{memory.kind}">{memory.content}</memory>'
            for memory in existing
        ]
        existing_block = "\n".join(existing_lines) if existing_lines else "(无)"
        dialogue = (
            f'<conversation scope="{scope}">\n'
            f'<user id="{user_id}">\n{user_text}\n</user>\n'
            f"<assistant>\n{assistant_text}\n</assistant>\n"
            "</conversation>"
        )
        content = (
            "请从下面的数据中抽取长期记忆，只输出 JSON：\n\n"
            "<existing_memories>\n"
            + existing_block
            + "\n</existing_memories>\n\n"
            + dialogue
        )
        messages = [
            LlmMessage(role="system", content=self._system_prompt),
            LlmMessage(role="user", content=content),
        ]
        started = time.perf_counter()
        response = await self._llm.chat(
            messages,
            model_role="utility",
            temperature=0.0,
            json_mode=True,
        )
        latency_ms = int((time.perf_counter() - started) * 1000)
        reasoning_content = response.reasoning_content or None
        payload = parse_json_object(response.text)
        raw_items = payload.get("memories")
        if not isinstance(raw_items, list):
            return ExtractionResult(memories=[], usage=response, latency_ms=latency_ms)

        allowed_ids = {memory.id for memory in existing}
        results: list[ExtractedMemory] = []
        seen: set[str] = set()
        for raw_value in cast(list[object], raw_items):
            raw = _json_object(raw_value)
            content_text = _clean_content(raw.get("content"), self._max_content_chars)
            if not content_text or content_text in seen:
                continue
            if _unsupported_self_alias_claim(content_text, user_text):
                logger.info("dropped unsupported self-alias claim from extraction")
                continue
            kind = str(raw.get("kind") or "fact").strip()
            if kind not in ALLOWED_KINDS:
                kind = "fact"
            importance = _clamp(raw.get("importance"), 0.5)
            confidence = _clamp(raw.get("confidence"), 0.5)
            if explicit:
                importance = max(importance, 0.7)
                confidence = max(confidence, 0.9)
            if confidence < self._min_confidence:
                continue
            seen.add(content_text)
            results.append(
                ExtractedMemory(
                    content=content_text,
                    kind=kind,
                    importance=importance,
                    confidence=confidence,
                    reasoning_content=reasoning_content,
                    supersedes=_parse_supersedes(raw.get("supersedes"), allowed_ids),
                    explicit=explicit,
                    shared=bool(raw.get("shared")) and scope.type == "group",
                )
            )
            if len(results) >= self._max_items:
                break
        return ExtractionResult(memories=results, usage=response, latency_ms=latency_ms)
