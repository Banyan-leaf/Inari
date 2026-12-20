#!/usr/bin/env python3
# Inari · 混合记忆检索：pgvector 语义候选 + pg_trgm 关键词候选，RRF 融合
# 文件：system/units/MemoryUnit/retrieval.py
# 版本：随 Inari 仓库统一管理
# 依赖：collections, jieba, logging, ports.memory, re, shared.memory_settings, typing, unicodedata
# 联动：被 composition.runtime, scripts.eval_memory, tests.integration.test_chat_flow, tests.integration.test_memory_postgres, tests.unit.test_memory_retrieval 等 导入
# 层级：L2 — 业务单元
"""混合记忆检索：pgvector 语义候选 + pg_trgm 关键词候选，RRF 融合。"""

from __future__ import annotations

from collections import defaultdict
import logging
import re
import unicodedata
from typing import Sequence
from uuid import UUID

from ports.memory import (
    HybridMemoryHit,
    MemoryRecord,
    MemoryScope,
    MemoryStore,
    ScoredMemory,
)
from shared.memory_settings import MemorySettings

_STOPWORDS = {
    "的", "了", "是", "吗", "呢", "啊", "吧", "和", "及", "与", "在", "有",
    "我", "你", "他", "她", "它", "我们", "你们", "他们", "她们",
    "什么", "怎么", "如何", "为什么", "谁", "哪里", "哪个", "多少",
    "这个", "那个", "这些", "那些", "之前", "以前", "刚才", "说过",
    "记得", "请问", "告诉", "知道", "一下", "可以", "能否", "是否",
    "有没有", "还是", "或者", "然后", "就是", "一个", "一些", "关于",
    "把", "被", "给", "跟", "对", "还", "又", "就", "都", "也", "很",
    "太", "能", "会", "要", "想", "请", "帮", "帮我", "麻烦",
}

_ASCII_TOKEN_RE = re.compile(r"[a-z0-9_][a-z0-9_.+-]*")
_CJK_RUN_RE = re.compile(r"[\u4e00-\u9fff]+")
_TRIM_CHARS = " \t\r\n，。！？、；：,.!?;:\"'“”‘’（）()[]{}<>《》"


# ============================================================================
# 1. 主要实现
# ============================================================================
def _clean_token(raw: str) -> str:
    """_clean_token：混合记忆检索：pgvector 语义候选 + pg_trgm 关键词候选，RRF 融合的内部辅助操作。

    Args:
        raw: 参数。（str）

    Returns:
        str。
    """
    token = raw.strip(_TRIM_CHARS).lower()
    if not token or token in _STOPWORDS:
        return ""
    if not any(ch.isalnum() for ch in token):
        return ""
    if token.isascii() and len(token) < 2:
        return ""
    return token


def _fallback_tokens(text: str) -> list[str]:
    """_fallback_tokens：混合记忆检索：pgvector 语义候选 + pg_trgm 关键词候选，RRF 融合的内部辅助操作。

    Args:
        text: 文本内容。（str）

    Returns:
        list[str]。
    """
    tokens = _ASCII_TOKEN_RE.findall(text)
    for run in _CJK_RUN_RE.findall(text):
        if len(run) <= 4:
            tokens.append(run)
        else:
            tokens.extend(run[i : i + 2] for i in range(len(run) - 1))
    return tokens


def _jieba_tokens(text: str) -> list[str]:
    """_jieba_tokens：混合记忆检索：pgvector 语义候选 + pg_trgm 关键词候选，RRF 融合的内部辅助操作。

    Args:
        text: 文本内容。（str）

    Returns:
        list[str]。
    """
    try:
        import jieba  # type: ignore[import-untyped]
    except ImportError:
        logging.getLogger(__name__).warning("jieba unavailable; using n-gram keyword fallback")
        return _fallback_tokens(text)

    jieba.setLogLevel(logging.ERROR)
    return list(jieba.lcut_for_search(text))


def extract_keywords(text: str, max_terms: int = 12) -> tuple[str, ...]:
    """提取用于 trigram 查询的关键词，保持出现顺序并去重。"""

    normalized = unicodedata.normalize("NFKC", text).lower().strip()
    if not normalized:
        return ()

    result: list[str] = []
    seen: set[str] = set()
    for raw in _jieba_tokens(normalized):
        token = _clean_token(raw)
        if not token or token in seen:
            continue
        seen.add(token)
        result.append(token)
        if len(result) >= max_terms:
            break

    if not result:
        fallback = _clean_token(normalized[:32])
        if fallback:
            result.append(fallback)

    return tuple(result)


def rrf_fuse(
    ranked_lists: Sequence[tuple[str, Sequence[ScoredMemory]]],
    *,
    rrf_k: int = 60,
    top_n: int = 5,
) -> list[HybridMemoryHit]:
    """Reciprocal Rank Fusion；同一来源内重复命中只计一次。"""

    if rrf_k < 0:
        raise ValueError("rrf_k must be >= 0")
    if top_n <= 0:
        return []

    scores: dict[UUID, float] = defaultdict(float)
    sources: dict[UUID, list[str]] = defaultdict(list)
    records: dict[UUID, MemoryRecord] = {}

    for source_name, items in ranked_lists:
        seen_in_source: set[UUID] = set()
        for rank, item in enumerate(items, start=1):
            memory = item.memory
            if memory.id in seen_in_source:
                continue
            seen_in_source.add(memory.id)
            records[memory.id] = memory
            scores[memory.id] += 1.0 / (rrf_k + rank)
            if source_name not in sources[memory.id]:
                sources[memory.id].append(source_name)

    ordered = sorted(
        records.values(),
        key=lambda memory: (
            -scores[memory.id],
            -memory.importance,
            -memory.confidence,
            str(memory.id),
        ),
    )
    return [
        HybridMemoryHit(
            memory=memory,
            score=scores[memory.id],
            sources=tuple(sources[memory.id]),
        )
        for memory in ordered[:top_n]
    ]


class HybridMemoryRetriever:
    """把向量候选与关键词候选融合为最终注入列表。"""

    def __init__(self, store: MemoryStore, settings: MemorySettings) -> None:
        """初始化实例。"""
        self._store = store
        self._settings = settings

    async def retrieve(
        self,
        scope: MemoryScope,
        query_text: str,
        *,
        query_embedding: list[float] | None = None,
        query_embedding_model: str | None = None,
        keywords: Sequence[str] | None = None,
        top_n: int | None = None,
        subject_user_id: str | None = None,
        include_shared: bool = True,
    ) -> list[HybridMemoryHit]:
        """retrieve：实现混合记忆检索：pgvector 语义候选 + pg_trgm 关键词候选，RRF 融合对应逻辑。

        Args:
            scope: 记忆作用域。（MemoryScope）
            query_text: 参数。（str）
            query_embedding: 参数。（list[float] | None）
            query_embedding_model: 参数。（str | None）
            keywords: 参数。（Sequence[str] | None）
            top_n: 参数。（int | None）
            subject_user_id: 参数。（str | None）
            include_shared: 参数。（bool）

        Returns:
            list[HybridMemoryHit]。
        """
        ranked_lists: list[tuple[str, Sequence[ScoredMemory]]] = []

        if query_embedding is not None:
            vector_hits = await self._store.vector_search(
                scope,
                query_embedding,
                limit=self._settings.candidate_limit,
                embedding_model=query_embedding_model,
                subject_user_id=subject_user_id,
                include_shared=include_shared,
            )
            ranked_lists.append(("vector", vector_hits))

        merged_terms: list[str] = []
        for raw in keywords or ():
            term = str(raw).strip()
            if term and term not in merged_terms:
                merged_terms.append(term)
        for term in extract_keywords(query_text, self._settings.keyword_max_terms):
            if term not in merged_terms:
                merged_terms.append(term)
        merged_terms = merged_terms[: self._settings.keyword_max_terms]

        if merged_terms:
            keyword_hits = await self._store.keyword_search(
                scope,
                merged_terms,
                limit=self._settings.candidate_limit,
                subject_user_id=subject_user_id,
                include_shared=include_shared,
            )
            ranked_lists.append(("keyword", keyword_hits))

        return rrf_fuse(
            ranked_lists,
            rrf_k=self._settings.rrf_k,
            top_n=self._settings.top_k if top_n is None else top_n,
        )
