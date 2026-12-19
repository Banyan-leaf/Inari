#!/usr/bin/env python3
# Inari · PostgreSQL 记忆仓储实现（asyncpg + pgvector + pg_trgm）
# 文件：system/adapters/driven/persistence/postgres_memory.py
# 版本：随 Inari 仓库统一管理
# 依赖：asyncpg, json, math, ports.memory, typing, uuid
# 联动：被 composition.runtime, scripts.backfill_graph, scripts.eval_memory, scripts.rebuild_graph_projection, scripts.reindex_embeddings, tests.integration.test_chat_flow 等 导入
# 层级：Adapter — Driven / persistence
"""PostgreSQL 记忆仓储实现（asyncpg + pgvector + pg_trgm）。"""

from __future__ import annotations

import json
import math
import unicodedata
from typing import Any
from uuid import UUID, uuid4

import asyncpg

from ports.memory import (
    ConversationSummary,
    LlmUsageRecord,
    MemoryRecord,
    MemoryScope,
    ScoredMemory,
    StoredMessage,
    TurnJob,
)

_MEMORY_COLUMNS = """
id, scope_type, scope_id, subject_user_id, kind, content, importance, confidence,
source_message_ids, valid_from, valid_to, is_active, metadata,
embedding_model, embedding_dim, created_at, updated_at, reasoning_content, superseded_by
"""

_MEMORY_COLUMNS_M = """
m.id, m.scope_type, m.scope_id, m.subject_user_id, m.kind, m.content,
m.importance, m.confidence, m.source_message_ids, m.valid_from, m.valid_to,
m.is_active, m.metadata, m.embedding_model, m.embedding_dim,
m.created_at, m.updated_at, m.reasoning_content, m.superseded_by
"""

_MESSAGE_COLUMNS = """
id, scope_type, scope_id, user_id, role, content, source_msg_id,
token_count, metadata, created_at, reasoning_content
"""


# ============================================================================
# 1. 主要实现
# ============================================================================
def _vector_literal(values: list[float]) -> str:
    """_vector_literal：PostgreSQL 记忆仓储实现（asyncpg + pgvector + pg_trgm）的内部辅助操作。

    Args:
        values: 参数。（list[float]）

    Returns:
        str。
    """
    if not values:
        raise ValueError("embedding must not be empty")
    parts: list[str] = []
    for value in values:
        number = float(value)
        if not math.isfinite(number):
            raise ValueError("embedding values must be finite")
        parts.append(f"{number:.8f}")
    return "[" + ",".join(parts) + "]"


def _jsonb(metadata: dict[str, Any] | None) -> str:
    """_jsonb：PostgreSQL 记忆仓储实现（asyncpg + pgvector + pg_trgm）的内部辅助操作。

    Args:
        metadata: 参数。（dict[str, Any] | None）

    Returns:
        str。
    """
    return json.dumps(metadata or {}, ensure_ascii=False, sort_keys=True)


def _loads_json(value: Any) -> dict[str, Any]:
    """_loads_json：PostgreSQL 记忆仓储实现（asyncpg + pgvector + pg_trgm）的内部辅助操作。

    Args:
        value: 参数。（Any）

    Returns:
        dict[str, Any]。
    """
    if isinstance(value, dict):
        return value
    if isinstance(value, str) and value:
        loaded = json.loads(value)
        if isinstance(loaded, dict):
            return loaded
    return {}


def _scope_from_row(row: asyncpg.Record) -> MemoryScope:
    """_scope_from_row：PostgreSQL 记忆仓储实现（asyncpg + pgvector + pg_trgm）的内部辅助操作。

    Args:
        row: 参数。（asyncpg.Record）

    Returns:
        MemoryScope。
    """
    return MemoryScope(type=row["scope_type"], id=row["scope_id"])


def _normalize_identity_text(text: str) -> str:
    """别名解析用的轻量归一化：保留符号（如纸♭中的♭），只做 NFKC/大小写/空白折叠。"""

    return " ".join(unicodedata.normalize("NFKC", str(text)).casefold().split())


def _row_to_message(row: asyncpg.Record) -> StoredMessage:
    """_row_to_message：PostgreSQL 记忆仓储实现（asyncpg + pgvector + pg_trgm）的内部辅助操作。

    Args:
        row: 参数。（asyncpg.Record）

    Returns:
        StoredMessage。
    """
    return StoredMessage(
        id=int(row["id"]),
        scope=_scope_from_row(row),
        user_id=str(row["user_id"]),
        role=str(row["role"]),
        content=str(row["content"]),
        source_msg_id=row["source_msg_id"],
        token_count=row["token_count"],
        metadata=_loads_json(row["metadata"]),
        created_at=row["created_at"],
        reasoning_content=row["reasoning_content"],
    )


def _row_to_memory(row: asyncpg.Record) -> MemoryRecord:
    """_row_to_memory：PostgreSQL 记忆仓储实现（asyncpg + pgvector + pg_trgm）的内部辅助操作。

    Args:
        row: 参数。（asyncpg.Record）

    Returns:
        MemoryRecord。
    """
    return MemoryRecord(
        id=row["id"],
        scope=_scope_from_row(row),
        subject_user_id=row["subject_user_id"],
        kind=str(row["kind"]),
        content=str(row["content"]),
        importance=float(row["importance"]),
        confidence=float(row["confidence"]),
        source_message_ids=tuple(int(v) for v in (row["source_message_ids"] or ())),
        valid_from=row["valid_from"],
        valid_to=row["valid_to"],
        is_active=bool(row["is_active"]),
        metadata=_loads_json(row["metadata"]),
        embedding_model=row["embedding_model"],
        embedding_dim=row["embedding_dim"],
        created_at=row["created_at"],
        updated_at=row["updated_at"],
        reasoning_content=row["reasoning_content"],
        superseded_by=row["superseded_by"],
    )


def _row_to_summary(row: asyncpg.Record) -> ConversationSummary:
    """_row_to_summary：PostgreSQL 记忆仓储实现（asyncpg + pgvector + pg_trgm）的内部辅助操作。

    Args:
        row: 参数。（asyncpg.Record）

    Returns:
        ConversationSummary。
    """
    return ConversationSummary(
        content=str(row["content"]),
        token_count=row["token_count"],
        through_message_id=row["through_message_id"],
    )


def _row_to_turn_job(row: asyncpg.Record) -> TurnJob:
    """_row_to_turn_job：PostgreSQL 记忆仓储实现（asyncpg + pgvector + pg_trgm）的内部辅助操作。

    Args:
        row: 参数。（asyncpg.Record）

    Returns:
        TurnJob。
    """
    return TurnJob(
        id=int(row["id"]),
        request_id=row["request_id"],
        scope=_scope_from_row(row),
        user_id=str(row["user_id"]),
        user_message_id=int(row["user_message_id"]),
        assistant_message_id=int(row["assistant_message_id"]),
        attempts=int(row["attempts"]),
        max_attempts=int(row["max_attempts"]),
    )


def _updated_count(status: str) -> int:
    """_updated_count：PostgreSQL 记忆仓储实现（asyncpg + pgvector + pg_trgm）的内部辅助操作。

    Args:
        status: 参数。（str）

    Returns:
        int。
    """
    try:
        return int(status.rsplit(" ", 1)[-1])
    except (ValueError, IndexError):
        return 0


class PostgresMemoryStore:
    """每个查询都显式带 scope，避免跨群/私聊泄漏。"""

    def __init__(self, pool: asyncpg.Pool) -> None:
        """初始化实例。"""
        self._pool = pool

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
        if not content.strip():
            raise ValueError("message content must not be empty")
        row = await self._pool.fetchrow(
            f"""
            INSERT INTO messages
                (scope_type, scope_id, user_id, role, content,
                 source_msg_id, token_count, metadata, reasoning_content)
            VALUES ($1, $2, $3, $4, $5, $6, $7, $8::jsonb, $9)
            RETURNING {_MESSAGE_COLUMNS}
            """,
            scope.type,
            scope.id,
            user_id,
            role,
            content,
            source_msg_id,
            token_count,
            _jsonb(metadata),
            reasoning_content,
        )
        return _row_to_message(row)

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
        if limit <= 0:
            return []
        rows = await self._pool.fetch(
            f"""
            SELECT {_MESSAGE_COLUMNS}
            FROM messages
            WHERE scope_type = $1 AND scope_id = $2
            ORDER BY created_at DESC, id DESC
            LIMIT $3
            """,
            scope.type,
            scope.id,
            limit,
        )
        return [_row_to_message(row) for row in reversed(rows)]

    async def recent_user_messages_excluding_scope(
        self, user_id: str, scope: MemoryScope, limit: int = 12
    ) -> list[StoredMessage]:
        """返回该用户在其他会话（私聊或其他群）中的近期消息。"""

        if limit <= 0:
            return []
        rows = await self._pool.fetch(
            f"""
            SELECT {_MESSAGE_COLUMNS}
            FROM messages
            WHERE user_id = $1
              AND NOT (scope_type = $2 AND scope_id = $3)
            ORDER BY created_at DESC, id DESC
            LIMIT $4
            """,
            str(user_id),
            scope.type,
            scope.id,
            limit,
        )
        return [_row_to_message(row) for row in reversed(rows)]

    async def resolve_identity_mentions(
        self, text: str, limit: int = 8
    ) -> list[dict[str, Any]]:
        """从一句话中解析出已知称呼对应的 QQ 候选身份。"""

        normalized = _normalize_identity_text(text)
        if not normalized or limit <= 0:
            return []
        rows = await self._pool.fetch(
            """
            WITH matches AS (
                SELECT a.alias AS alias, a.subject_user_id, a.source, a.confidence
                FROM user_aliases a
                WHERE a.is_active
                  AND char_length(a.normalized_alias) >= 2
                  AND position(a.normalized_alias in $1) > 0
                UNION ALL
                SELECT g.card AS alias, g.user_id AS subject_user_id,
                       'group_card' AS source, 0.8::real AS confidence
                FROM group_member_profiles g
                WHERE g.card IS NOT NULL
                  AND char_length(g.card) >= 2
                  AND position(lower(g.card) in $1) > 0
                UNION ALL
                SELECT g.nickname AS alias, g.user_id AS subject_user_id,
                       'group_nickname' AS source, 0.75::real AS confidence
                FROM group_member_profiles g
                WHERE g.nickname IS NOT NULL
                  AND char_length(g.nickname) >= 2
                  AND position(lower(g.nickname) in $1) > 0
                UNION ALL
                SELECT u.nickname AS alias, u.user_id AS subject_user_id,
                       'qq_nickname' AS source, 0.7::real AS confidence
                FROM user_profiles u
                WHERE u.nickname IS NOT NULL
                  AND char_length(u.nickname) >= 2
                  AND position(lower(u.nickname) in $1) > 0
            )
            SELECT m.alias, m.subject_user_id, m.source, m.confidence,
                   up.nickname AS qq_nickname,
                   (
                       SELECT string_agg(DISTINCT g.card, ' / ')
                       FROM group_member_profiles g
                       WHERE g.user_id = m.subject_user_id
                         AND g.card IS NOT NULL AND g.card <> ''
                   ) AS group_cards
            FROM matches m
            LEFT JOIN user_profiles up ON up.user_id = m.subject_user_id
            ORDER BY m.confidence DESC, char_length(m.alias) DESC
            LIMIT $2
            """,
            normalized,
            limit,
        )
        result: list[dict[str, Any]] = []
        seen: set[tuple[str, str]] = set()
        for row in rows:
            alias = str(row["alias"] or "").strip()
            subject = str(row["subject_user_id"] or "").strip()
            key = (alias.casefold(), subject)
            if not alias or not subject or key in seen:
                continue
            seen.add(key)
            result.append(
                {
                    "alias": alias,
                    "subject_user_id": subject,
                    "source": str(row["source"] or ""),
                    "confidence": float(row["confidence"] or 0.0),
                    "qq_nickname": str(row["qq_nickname"] or ""),
                    "group_cards": str(row["group_cards"] or ""),
                }
            )
        return result

    async def list_user_aliases(
        self, *, subject_user_id: str | None = None, q: str | None = None, limit: int = 100
    ) -> list[dict[str, Any]]:
        if limit <= 0:
            return []
        args: list[Any] = []
        conditions = ["is_active"]
        if subject_user_id:
            args.append(str(subject_user_id))
            conditions.append(f"subject_user_id = ${len(args)}")
        if q and q.strip():
            args.append(f"%{q.strip().lower()}%")
            conditions.append(
                f"(lower(alias) LIKE ${len(args)} OR normalized_alias LIKE ${len(args)})"
            )
        args.append(limit)
        rows = await self._pool.fetch(
            f"""
            SELECT alias, normalized_alias, subject_user_id, source, confidence,
                   is_active, created_at, updated_at
            FROM user_aliases
            WHERE {' AND '.join(conditions)}
            ORDER BY confidence DESC, alias
            LIMIT ${len(args)}
            """,
            *args,
        )
        return [dict(row) for row in rows]

    async def upsert_user_alias(
        self,
        *,
        alias: str,
        subject_user_id: str,
        source: str = "manual",
        confidence: float = 0.95,
    ) -> dict[str, Any]:
        alias = " ".join(str(alias).split()).strip()
        subject = str(subject_user_id).strip()
        normalized = _normalize_identity_text(alias)
        if not alias or not normalized or not subject:
            raise ValueError("alias and subject_user_id are required")
        row = await self._pool.fetchrow(
            """
            INSERT INTO user_aliases
                (alias, normalized_alias, subject_user_id, source, confidence)
            VALUES ($1, $2, $3, $4, $5)
            ON CONFLICT (normalized_alias, subject_user_id) DO UPDATE SET
                alias = EXCLUDED.alias,
                source = EXCLUDED.source,
                confidence = EXCLUDED.confidence,
                is_active = true,
                updated_at = now()
            RETURNING alias, normalized_alias, subject_user_id, source,
                      confidence, is_active, created_at, updated_at
            """,
            alias,
            normalized,
            subject,
            source,
            max(0.0, min(1.0, float(confidence))),
        )
        return dict(row)

    async def deactivate_user_alias(
        self, *, alias: str, subject_user_id: str
    ) -> bool:
        normalized = _normalize_identity_text(alias)
        status = await self._pool.execute(
            """
            UPDATE user_aliases
            SET is_active = false, updated_at = now()
            WHERE normalized_alias = $1 AND subject_user_id = $2 AND is_active
            """,
            normalized,
            str(subject_user_id),
        )
        return status.endswith(" 1")

    async def recent_group_messages_for_user(
        self, user_id: str, limit: int = 12
    ) -> list[StoredMessage]:
        """返回该用户所在群（群成员档案或自身发言可证明）的近期消息，供私聊上下文使用。"""

        if limit <= 0:
            return []
        rows = await self._pool.fetch(
            f"""
            SELECT {_MESSAGE_COLUMNS}
            FROM messages m
            WHERE m.scope_type = 'group'
              AND (
                  EXISTS (
                      SELECT 1 FROM group_member_profiles g
                      WHERE g.group_id = m.scope_id AND g.user_id = $1
                  )
                  OR m.user_id = $1
              )
            ORDER BY m.created_at DESC, m.id DESC
            LIMIT $2
            """,
            str(user_id),
            limit,
        )
        return [_row_to_message(row) for row in reversed(rows)]

    async def list_user_memory_scopes(self, user_id: str) -> list[MemoryScope]:
        """返回该用户有活跃记忆的 scope、私聊 scope，以及其所在群的 scope。"""

        rows = await self._pool.fetch(
            """
            SELECT DISTINCT scope_type, scope_id
            FROM (
                SELECT scope_type, scope_id
                FROM memories
                WHERE is_active
                  AND (
                      subject_user_id = $1
                      OR (scope_type = 'private' AND scope_id = $1)
                  )
                UNION
                SELECT 'group' AS scope_type, group_id AS scope_id
                FROM group_member_profiles
                WHERE user_id = $1
                UNION
                SELECT DISTINCT 'group' AS scope_type, scope_id
                FROM messages
                WHERE scope_type = 'group' AND user_id = $1
            ) scopes
            ORDER BY scope_type, scope_id
            """,
            str(user_id),
        )
        return [
            MemoryScope(str(row["scope_type"]), str(row["scope_id"]))
            for row in rows
        ]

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
        if not content.strip():
            raise ValueError("memory content must not be empty")
        if not 0.0 <= importance <= 1.0:
            raise ValueError("importance must be within [0, 1]")
        if not 0.0 <= confidence <= 1.0:
            raise ValueError("confidence must be within [0, 1]")

        embedding_literal: str | None = None
        embedding_dim: int | None = None
        if embedding is not None:
            if not embedding:
                embedding = None
            else:
                embedding_literal = _vector_literal(embedding)
                embedding_dim = len(embedding)
                if not embedding_model:
                    raise ValueError("embedding_model is required with embedding")

        row = await self._pool.fetchrow(
            f"""
            INSERT INTO memories
                (id, scope_type, scope_id, subject_user_id, kind, content,
                 embedding, embedding_model, embedding_dim, importance, confidence,
                 source_message_ids, metadata, reasoning_content)
            VALUES ($1, $2, $3, $4, $5, $6, $7::vector, $8, $9, $10, $11,
                    $12::bigint[], $13::jsonb, $14)
            RETURNING {_MEMORY_COLUMNS}
            """,
            uuid4(),
            scope.type,
            scope.id,
            subject_user_id,
            kind,
            content,
            embedding_literal,
            embedding_model if embedding_literal else None,
            embedding_dim,
            importance,
            confidence,
            [int(v) for v in (source_message_ids or [])],
            _jsonb(metadata),
            reasoning_content,
        )
        return _row_to_memory(row)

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
        args: list[Any] = [scope.type, scope.id, content]
        subject_filter = ""
        if subject_user_id is not None:
            args.append(subject_user_id)
            placeholder = f"${len(args)}"
            if include_shared:
                subject_filter = (
                    f" AND (subject_user_id = {placeholder} OR subject_user_id IS NULL)"
                )
            else:
                subject_filter = f" AND subject_user_id = {placeholder}"
        row = await self._pool.fetchrow(
            f"""
            SELECT {_MEMORY_COLUMNS}
            FROM memories
            WHERE scope_type = $1
              AND scope_id = $2
              AND is_active
              AND content = $3
              {subject_filter}
            ORDER BY created_at DESC
            LIMIT 1
            """,
            *args,
        )
        if row is None:
            # 标点/空白差异也视为同一条记忆，避免重复写入。
            row = await self._pool.fetchrow(
                f"""
                SELECT {_MEMORY_COLUMNS}
                FROM memories
                WHERE scope_type = $1
                  AND scope_id = $2
                  AND is_active
                  AND regexp_replace(lower(content), '[[:space:][:punct:]]', '', 'g')
                      = regexp_replace(lower($3), '[[:space:][:punct:]]', '', 'g')
                  {subject_filter}
                ORDER BY created_at DESC
                LIMIT 1
                """,
                *args,
            )
        return _row_to_memory(row) if row is not None else None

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
        if limit <= 0:
            return []
        vector = _vector_literal(embedding)
        vector_dim = len(embedding)
        # 与 HNSW 表达式索引 ((embedding::vector(N)) vector_cosine_ops) 对齐。
        distance = f"(embedding::vector({vector_dim}) <=> $3::vector({vector_dim}))"
        args: list[Any] = [scope.type, scope.id, vector, vector_dim]
        subject_filter = ""
        if subject_user_id is not None:
            args.append(subject_user_id)
            placeholder = f"${len(args)}"
            if include_shared:
                subject_filter = (
                    f" AND (subject_user_id = {placeholder} OR subject_user_id IS NULL)"
                )
            else:
                subject_filter = f" AND subject_user_id = {placeholder}"
        model_filter = ""
        if embedding_model:
            args.append(embedding_model)
            model_filter = f" AND embedding_model = ${len(args)}"

        limit_placeholder = f"${len(args) + 1}"
        args.append(limit)
        rows = await self._pool.fetch(
            f"""
            SELECT {_MEMORY_COLUMNS},
                   1 - {distance} AS score
            FROM memories
            WHERE scope_type = $1
              AND scope_id = $2
              AND is_active
              AND embedding IS NOT NULL
              AND embedding_dim = $4
              {model_filter}
              {subject_filter}
            ORDER BY {distance} ASC
            LIMIT {limit_placeholder}
            """,
            *args,
        )
        return [
            ScoredMemory(memory=_row_to_memory(row), score=float(row["score"]))
            for row in rows
        ]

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
        if limit <= 0:
            return []
        terms = [term.strip() for term in keywords if term and term.strip()]
        if not terms:
            return []

        args: list[Any] = [scope.type, scope.id, terms]
        subject_filter = ""
        if subject_user_id is not None:
            args.append(subject_user_id)
            placeholder = f"${len(args)}"
            if include_shared:
                subject_filter = (
                    f" AND (m.subject_user_id = {placeholder} OR m.subject_user_id IS NULL)"
                )
            else:
                subject_filter = f" AND m.subject_user_id = {placeholder}"
        limit_placeholder = f"${len(args) + 1}"
        args.append(limit)
        rows = await self._pool.fetch(
            f"""
            SELECT {_MEMORY_COLUMNS_M},
                   MAX(
                       CASE
                           WHEN position(lower(terms.term) in lower(m.content)) > 0
                               THEN 1.0
                           ELSE similarity(m.content, terms.term)
                       END
                   ) AS score
            FROM memories m
            CROSS JOIN unnest($3::text[]) AS terms(term)
            WHERE m.scope_type = $1
              AND m.scope_id = $2
              AND m.is_active
              {subject_filter}
              AND (
                  position(lower(terms.term) in lower(m.content)) > 0
                  OR similarity(m.content, terms.term) >= 0.08
              )
            GROUP BY m.id
            ORDER BY score DESC, m.importance DESC, m.created_at DESC
            LIMIT {limit_placeholder}
            """,
            *args,
        )
        return [
            ScoredMemory(memory=_row_to_memory(row), score=float(row["score"]))
            for row in rows
        ]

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
        if limit <= 0:
            return []
        rows = await self._pool.fetch(
            f"""
            SELECT {_MEMORY_COLUMNS}
            FROM memories
            WHERE scope_type = $1
              AND scope_id = $2
              AND ($3::text IS NULL OR subject_user_id = $3)
              AND ($4 OR is_active)
            ORDER BY importance DESC, created_at DESC
            LIMIT $5
            """,
            scope.type,
            scope.id,
            subject_user_id,
            include_inactive,
            limit,
        )
        return [_row_to_memory(row) for row in rows]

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
        row = await self._pool.fetchrow(
            f"""
            SELECT {_MEMORY_COLUMNS}
            FROM memories
            WHERE id = $1
              AND scope_type = $2
              AND scope_id = $3
              AND is_active
            """,
            memory_id,
            scope.type,
            scope.id,
        )
        return _row_to_memory(row) if row is not None else None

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
        status = await self._pool.execute(
            """
            UPDATE memories
            SET embedding = $1::vector,
                embedding_model = $2,
                embedding_dim = $3,
                updated_at = now()
            WHERE id = $4
              AND scope_type = $5
              AND scope_id = $6
              AND is_active
            """,
            _vector_literal(embedding),
            embedding_model,
            len(embedding),
            memory_id,
            scope.type,
            scope.id,
        )
        return status.endswith(" 1")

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
        status = await self._pool.execute(
            """
            UPDATE memories
            SET confidence = GREATEST(confidence, $4),
                importance = GREATEST(importance, $5),
                metadata = metadata || $6::jsonb,
                updated_at = now()
            WHERE id = $1
              AND scope_type = $2
              AND scope_id = $3
              AND is_active
            """,
            memory_id,
            scope.type,
            scope.id,
            confidence,
            importance,
            json.dumps(metadata or {}, ensure_ascii=False, sort_keys=True),
        )
        return status.endswith(" 1")

    async def _refresh_relation(self, conn: asyncpg.Connection, relation_id: UUID) -> None:
        """_refresh_relation：PostgreSQL 记忆仓储实现（asyncpg + pgvector + pg_trgm）的内部辅助操作。

        Args:
            conn: 参数。（asyncpg.Connection）
            relation_id: 参数。（UUID）

        Returns:
            None。
        """
        await conn.execute(
            """
            UPDATE graph_relations r
            SET is_active = COALESCE(agg.active, FALSE),
                confidence = COALESCE(agg.max_confidence, r.confidence),
                valid_to = CASE
                    WHEN COALESCE(agg.active, FALSE) THEN NULL
                    ELSE COALESCE(r.valid_to, now())
                END,
                updated_at = now()
            FROM (
                SELECT bool_or(e.is_active AND m.is_active) AS active,
                       max(CASE WHEN e.is_active AND m.is_active THEN e.confidence END) AS max_confidence
                FROM graph_relation_evidence e
                JOIN memories m ON m.id = e.memory_id
                WHERE e.relation_id = $1
            ) agg
            WHERE r.id = $1
            """,
            relation_id,
        )

    async def _on_memories_deactivated(
        self, conn: asyncpg.Connection, scope: MemoryScope, memory_ids: list[UUID]
    ) -> None:
        """_on_memories_deactivated：PostgreSQL 记忆仓储实现（asyncpg + pgvector + pg_trgm）的内部辅助操作。

        Args:
            conn: 参数。（asyncpg.Connection）
            scope: 记忆作用域。（MemoryScope）
            memory_ids: 参数。（list[UUID]）

        Returns:
            None。
        """
        if not memory_ids:
            return
        rows = await conn.fetch(
            """
            SELECT DISTINCT relation_id
            FROM graph_relation_evidence
            WHERE memory_id = ANY($1::uuid[])
            """,
            memory_ids,
        )
        for row in rows:
            await self._refresh_relation(conn, row["relation_id"])
        await conn.execute(
            """
            INSERT INTO graph_outbox
                (memory_id, scope_type, scope_id, status, attempts, next_retry_at, last_error)
            SELECT unnest($1::uuid[]), $2, $3, 'pending', 0, now(), NULL
            ON CONFLICT (memory_id) DO UPDATE SET
                status = 'pending',
                attempts = 0,
                next_retry_at = now(),
                last_error = NULL,
                updated_at = now()
            """,
            memory_ids,
            scope.type,
            scope.id,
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
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                row = await conn.fetchrow(
                    """
                    UPDATE memories
                    SET is_active = FALSE,
                        valid_to = now(),
                        superseded_by = $2,
                        updated_at = now()
                    WHERE id = $1
                      AND scope_type = $3
                      AND scope_id = $4
                      AND is_active
                    RETURNING id
                    """,
                    memory_id,
                    new_memory_id,
                    scope.type,
                    scope.id,
                )
                if row is None:
                    return False
                await self._on_memories_deactivated(conn, scope, [row["id"]])
                return True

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

        embedding_literal = _vector_literal(embedding) if embedding is not None else None
        embedding_dim = len(embedding) if embedding is not None else None
        row = await self._pool.fetchrow(
            f"""
            UPDATE memories
            SET content = $3,
                embedding = $4::vector,
                embedding_model = $5,
                embedding_dim = $6,
                metadata = metadata || $7::jsonb,
                updated_at = now()
            WHERE id = $1
              AND scope_type = $2
              AND scope_id = $8
            RETURNING {_MEMORY_COLUMNS}
            """,
            memory_id,
            scope.type,
            content,
            embedding_literal,
            embedding_model,
            embedding_dim,
            _jsonb(metadata_patch or {}),
            scope.id,
        )
        return _row_to_memory(row) if row is not None else None

    async def deactivate_memory(self, scope: MemoryScope, memory_id: UUID) -> bool:
        """deactivate_memory：实现PostgreSQL 记忆仓储实现（asyncpg + pgvector + pg_trgm）对应逻辑。

        Args:
            scope: 记忆作用域。（MemoryScope）
            memory_id: 参数。（UUID）

        Returns:
            bool。
        """
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                row = await conn.fetchrow(
                    """
                    UPDATE memories
                    SET is_active = FALSE,
                        valid_to = now(),
                        updated_at = now()
                    WHERE id = $1
                      AND scope_type = $2
                      AND scope_id = $3
                      AND is_active
                    RETURNING id
                    """,
                    memory_id,
                    scope.type,
                    scope.id,
                )
                if row is None:
                    return False
                await self._on_memories_deactivated(conn, scope, [row["id"]])
                return True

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
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                rows = await conn.fetch(
                    """
                    UPDATE memories
                    SET is_active = FALSE,
                        valid_to = now(),
                        updated_at = now()
                    WHERE scope_type = $1
                      AND scope_id = $2
                      AND is_active
                      AND ($3::text IS NULL OR subject_user_id = $3)
                    RETURNING id
                    """,
                    scope.type,
                    scope.id,
                    subject_user_id,
                )
                memory_ids = [row["id"] for row in rows]
                if memory_ids:
                    await self._on_memories_deactivated(conn, scope, memory_ids)
                return len(memory_ids)

    async def get_summary(self, scope: MemoryScope) -> str | None:
        """get_summary：实现PostgreSQL 记忆仓储实现（asyncpg + pgvector + pg_trgm）对应逻辑。

        Args:
            scope: 记忆作用域。（MemoryScope）

        Returns:
            str | None。
        """
        return await self._pool.fetchval(
            """
            SELECT content
            FROM conversation_summaries
            WHERE scope_type = $1 AND scope_id = $2
            """,
            scope.type,
            scope.id,
        )

    async def get_summary_record(
        self, scope: MemoryScope
    ) -> ConversationSummary | None:
        """get_summary_record：实现PostgreSQL 记忆仓储实现（asyncpg + pgvector + pg_trgm）对应逻辑。

        Args:
            scope: 记忆作用域。（MemoryScope）

        Returns:
            ConversationSummary | None。
        """
        row = await self._pool.fetchrow(
            """
            SELECT content, token_count, through_message_id
            FROM conversation_summaries
            WHERE scope_type = $1 AND scope_id = $2
            """,
            scope.type,
            scope.id,
        )
        return _row_to_summary(row) if row is not None else None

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
        if not content.strip():
            raise ValueError("summary content must not be empty")
        await self._pool.execute(
            """
            INSERT INTO conversation_summaries
                (scope_type, scope_id, content, token_count, through_message_id, updated_at)
            VALUES ($1, $2, $3, $4, $5, now())
            ON CONFLICT (scope_type, scope_id)
            DO UPDATE SET content = EXCLUDED.content,
                          token_count = EXCLUDED.token_count,
                          through_message_id = EXCLUDED.through_message_id,
                          updated_at = now()
            """,
            scope.type,
            scope.id,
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
        """log_retrieval：实现PostgreSQL 记忆仓储实现（asyncpg + pgvector + pg_trgm）对应逻辑。

        Args:
            scope: 记忆作用域。（MemoryScope）
            query_text: 参数。（str）
            memory_ids: 参数。（list[UUID]）
            scores: 参数。（dict[str, Any]）
            injected_tokens: 参数。（int）
            request_id: 参数。（str | None）

        Returns:
            None。
        """
        await self._pool.execute(
            """
            INSERT INTO retrieval_logs
                (scope_type, scope_id, query_text, memory_ids, scores,
                 injected_tokens, request_id)
            VALUES ($1, $2, $3, $4::uuid[], $5::jsonb, $6, $7)
            """,
            scope.type,
            scope.id,
            query_text,
            memory_ids,
            json.dumps(scores, ensure_ascii=False, sort_keys=True),
            max(0, int(injected_tokens)),
            request_id,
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
        if limit <= 0:
            return []
        rows = await self._pool.fetch(
            f"""
            SELECT {_MESSAGE_COLUMNS}
            FROM messages
            WHERE scope_type = $1
              AND scope_id = $2
              AND id > $3
            ORDER BY id ASC
            LIMIT $4
            """,
            scope.type,
            scope.id,
            after_message_id or 0,
            limit,
        )
        return [_row_to_message(row) for row in rows]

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
        if not message_ids:
            return []
        rows = await self._pool.fetch(
            f"""
            SELECT {_MESSAGE_COLUMNS}
            FROM messages
            WHERE scope_type = $1
              AND scope_id = $2
              AND id = ANY($3::bigint[])
            ORDER BY id ASC
            """,
            scope.type,
            scope.id,
            [int(message_id) for message_id in message_ids],
        )
        return [_row_to_message(row) for row in rows]

    async def log_llm_usage(self, record: LlmUsageRecord) -> None:
        """log_llm_usage：实现PostgreSQL 记忆仓储实现（asyncpg + pgvector + pg_trgm）对应逻辑。

        Args:
            record: 参数。（LlmUsageRecord）

        Returns:
            None。
        """
        await self._pool.execute(
            """
            INSERT INTO llm_usage_logs
                (request_id, scope_type, scope_id, stage, model,
                 prompt_tokens, completion_tokens, reasoning_tokens,
                 total_tokens, latency_ms, success, error_type)
            VALUES ($1, $2, $3, $4, $5, $6, $7, $8, $9, $10, $11, $12)
            """,
            record.request_id,
            record.scope.type,
            record.scope.id,
            record.stage,
            record.model,
            max(0, int(record.prompt_tokens)),
            max(0, int(record.completion_tokens)),
            max(0, int(record.reasoning_tokens)),
            max(0, int(record.total_tokens)),
            max(0, int(record.latency_ms)),
            bool(record.success),
            record.error_type,
        )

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
        """enqueue_turn_job：实现PostgreSQL 记忆仓储实现（asyncpg + pgvector + pg_trgm）对应逻辑。

        Args:
            scope: 记忆作用域。（MemoryScope）
            user_id: QQ 用户 ID。（str）
            user_message_id: 参数。（int）
            assistant_message_id: 参数。（int）
            request_id: 参数。（str | None）
            max_attempts: 参数。（int）

        Returns:
            int | None。
        """
        job_id = await self._pool.fetchval(
            """
            INSERT INTO turn_jobs
                (request_id, scope_type, scope_id, user_id,
                 user_message_id, assistant_message_id, max_attempts)
            VALUES ($1, $2, $3, $4, $5, $6, $7)
            ON CONFLICT (user_message_id, assistant_message_id) DO NOTHING
            RETURNING id
            """,
            request_id,
            scope.type,
            scope.id,
            user_id,
            user_message_id,
            assistant_message_id,
            max(1, int(max_attempts)),
        )
        return int(job_id) if job_id is not None else None

    async def claim_turn_job(self) -> TurnJob | None:
        """claim_turn_job：实现PostgreSQL 记忆仓储实现（asyncpg + pgvector + pg_trgm）对应逻辑。

        Returns:
            TurnJob | None。
        """
        async with self._pool.acquire() as conn:
            async with conn.transaction():
                row = await conn.fetchrow(
                    """
                    SELECT id, request_id, scope_type, scope_id, user_id,
                           user_message_id, assistant_message_id, attempts, max_attempts
                    FROM turn_jobs
                    WHERE status = 'pending'
                      AND next_retry_at <= now()
                    ORDER BY id ASC
                    FOR UPDATE SKIP LOCKED
                    LIMIT 1
                    """
                )
                if row is None:
                    return None
                await conn.execute(
                    "UPDATE turn_jobs SET status = 'processing', updated_at = now() WHERE id = $1",
                    row["id"],
                )
                return _row_to_turn_job(row)

    async def mark_turn_job_done(self, job_id: int) -> bool:
        """mark_turn_job_done：实现PostgreSQL 记忆仓储实现（asyncpg + pgvector + pg_trgm）对应逻辑。

        Args:
            job_id: 参数。（int）

        Returns:
            bool。
        """
        status = await self._pool.execute(
            """
            UPDATE turn_jobs
            SET status = 'done', updated_at = now()
            WHERE id = $1 AND status = 'processing'
            """,
            job_id,
        )
        return status.endswith(" 1")

    async def fail_turn_job(
        self,
        job_id: int,
        error_type: str,
        retry_delay_seconds: int,
    ) -> str | None:
        """fail_turn_job：实现PostgreSQL 记忆仓储实现（asyncpg + pgvector + pg_trgm）对应逻辑。

        Args:
            job_id: 参数。（int）
            error_type: 参数。（str）
            retry_delay_seconds: 参数。（int）

        Returns:
            str | None。
        """
        row = await self._pool.fetchrow(
            """
            UPDATE turn_jobs
            SET attempts = attempts + 1,
                status = CASE WHEN attempts + 1 >= max_attempts THEN 'failed' ELSE 'pending' END,
                next_retry_at = CASE
                    WHEN attempts + 1 >= max_attempts THEN next_retry_at
                    ELSE now() + ($2 * interval '1 second')
                END,
                last_error = $3,
                updated_at = now()
            WHERE id = $1 AND status = 'processing'
            RETURNING status
            """,
            job_id,
            max(0, int(retry_delay_seconds)),
            error_type,
        )
        return str(row["status"]) if row is not None else None

    async def requeue_processing_jobs(self) -> int:
        """requeue_processing_jobs：实现PostgreSQL 记忆仓储实现（asyncpg + pgvector + pg_trgm）对应逻辑。

        Returns:
            int。
        """
        status = await self._pool.execute(
            """
            UPDATE turn_jobs
            SET status = 'pending', updated_at = now()
            WHERE status = 'processing'
            """
        )
        return _updated_count(status)
