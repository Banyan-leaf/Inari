"""PostgreSQL identity aliases and cross-scope context repository."""

from __future__ import annotations

import json
import unicodedata
from typing import Any, cast

import asyncpg

from ports.context import IdentityMatch
from ports.memory import MemoryScope, ScopeType, StoredMessage

_MESSAGE_COLUMNS = """
id, scope_type, scope_id, user_id, role, content, source_msg_id,
token_count, metadata, created_at, reasoning_content
"""


def _normalize_identity_text(text: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", str(text)).casefold().split())


def _metadata(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return cast(dict[str, Any], value)
    if isinstance(value, str) and value:
        loaded = json.loads(value)
        if isinstance(loaded, dict):
            return cast(dict[str, Any], loaded)
    return {}


def _row_to_message(row: asyncpg.Record) -> StoredMessage:
    return StoredMessage(
        id=int(row["id"]),
        scope=MemoryScope(
            type=cast(ScopeType, str(row["scope_type"])),
            id=str(row["scope_id"]),
        ),
        user_id=str(row["user_id"]),
        role=str(row["role"]),
        content=str(row["content"]),
        source_msg_id=row["source_msg_id"],
        token_count=row["token_count"],
        metadata=_metadata(row["metadata"]),
        created_at=row["created_at"],
        reasoning_content=row["reasoning_content"],
    )


class PostgresIdentityRepository:
    """Own identity mention resolution, aliases and identity-scoped history."""

    def __init__(self, pool: asyncpg.Pool) -> None:
        self._pool = pool

    async def recent_user_messages_excluding_scope(
        self, user_id: str, scope: MemoryScope, limit: int = 12
    ) -> list[StoredMessage]:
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
    ) -> list[IdentityMatch]:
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
        result: list[IdentityMatch] = []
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
        self,
        *,
        subject_user_id: str | None = None,
        q: str | None = None,
        limit: int = 100,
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
        clean_alias = " ".join(str(alias).split()).strip()
        subject = str(subject_user_id).strip()
        normalized = _normalize_identity_text(clean_alias)
        if not clean_alias or not normalized or not subject:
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
            clean_alias,
            normalized,
            subject,
            source,
            max(0.0, min(1.0, float(confidence))),
        )
        if row is None:
            raise RuntimeError("alias upsert returned no row")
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
            MemoryScope(
                type=cast(ScopeType, str(row["scope_type"])),
                id=str(row["scope_id"]),
            )
            for row in rows
        ]
