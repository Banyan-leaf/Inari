"""PostgreSQL conversation message and rolling-summary repository."""

from __future__ import annotations

import json
from typing import Any, cast

import asyncpg

from ports.memory import ConversationSummary, MemoryScope, StoredMessage

_MESSAGE_COLUMNS = """
id, scope_type, scope_id, user_id, role, content, source_msg_id,
token_count, metadata, created_at, reasoning_content
"""


def _loads_json(value: Any) -> dict[str, Any]:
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
        scope=MemoryScope(type=row["scope_type"], id=row["scope_id"]),
        user_id=str(row["user_id"]),
        role=str(row["role"]),
        content=str(row["content"]),
        source_msg_id=row["source_msg_id"],
        token_count=row["token_count"],
        metadata=_loads_json(row["metadata"]),
        created_at=row["created_at"],
        reasoning_content=row["reasoning_content"],
    )


def _row_to_summary(row: asyncpg.Record) -> ConversationSummary:
    return ConversationSummary(
        content=str(row["content"]),
        token_count=row["token_count"],
        through_message_id=row["through_message_id"],
    )


class PostgresConversationRepository:
    """Own scoped message history and its rolling summary projection."""

    def __init__(self, pool: asyncpg.Pool) -> None:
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
            json.dumps(metadata or {}, ensure_ascii=False, sort_keys=True),
            reasoning_content,
        )
        if row is None:
            raise RuntimeError("message insert returned no row")
        return _row_to_message(row)

    async def recent_messages(
        self, scope: MemoryScope, limit: int = 8
    ) -> list[StoredMessage]:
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

    async def messages_after(
        self,
        scope: MemoryScope,
        after_message_id: int | None,
        limit: int = 30,
    ) -> list[StoredMessage]:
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

    async def get_summary(self, scope: MemoryScope) -> str | None:
        value = await self._pool.fetchval(
            """
            SELECT content
            FROM conversation_summaries
            WHERE scope_type = $1 AND scope_id = $2
            """,
            scope.type,
            scope.id,
        )
        return str(value) if value is not None else None

    async def get_summary_record(
        self, scope: MemoryScope
    ) -> ConversationSummary | None:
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
