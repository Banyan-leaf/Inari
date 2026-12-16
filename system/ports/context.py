"""上下文/查询改写/检索端口。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol, Sequence

from ports.memory import HybridMemoryHit, MemoryScope, StoredMessage


@dataclass(frozen=True, slots=True)
class RewrittenQuery:
    query: str
    keywords: tuple[str, ...]
    usage: Any | None = None
    latency_ms: int = 0


class QueryRewriter(Protocol):
    async def rewrite(
        self, current_text: str, history: Sequence[StoredMessage]
    ) -> RewrittenQuery: ...


class MemoryRetriever(Protocol):
    async def retrieve(
        self,
        scope: MemoryScope,
        query_text: str,
        *,
        query_embedding: list[float] | None = None,
        query_embedding_model: str | None = None,
        keywords: Sequence[str] | None = None,
        top_n: int | None = None,
    ) -> list[HybridMemoryHit]: ...
