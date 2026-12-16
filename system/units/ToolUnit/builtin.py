"""M3 内置只读工具；更多工具后续通过 MCP Manager 注册。"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from ports.memory import MemoryScope, MemoryStore
from ports.tools import ToolContext, ToolManifest, ToolResult

_NO_ARG_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {},
    "additionalProperties": False,
}
_SHANGHAI_TZ = timezone(timedelta(hours=8))


class CurrentTimeTool:
    manifest = ToolManifest(
        name="get_current_time",
        description="获取当前北京时间（Asia/Shanghai），无需参数。",
        parameters=_NO_ARG_SCHEMA,
        risk="read",
    )

    async def execute(
        self, arguments: dict[str, Any], context: ToolContext
    ) -> ToolResult:
        now = datetime.now(_SHANGHAI_TZ)
        return ToolResult(
            True,
            now.strftime("%Y-%m-%d %H:%M:%S (Asia/Shanghai)"),
        )


class EchoTextTool:
    manifest = ToolManifest(
        name="echo_text",
        description="原样回显给定文本，用于确认工具调用链路。",
        parameters={
            "type": "object",
            "properties": {
                "text": {"type": "string", "minLength": 1, "maxLength": 500}
            },
            "required": ["text"],
            "additionalProperties": False,
        },
        risk="read",
    )

    async def execute(
        self, arguments: dict[str, Any], context: ToolContext
    ) -> ToolResult:
        return ToolResult(True, str(arguments["text"]))


class CountMemoriesTool:
    manifest = ToolManifest(
        name="count_my_memories",
        description="统计当前会话中与当前用户相关的活跃长期记忆数量，无需参数。",
        parameters=_NO_ARG_SCHEMA,
        risk="read",
    )

    def __init__(self, store: MemoryStore) -> None:
        self._store = store

    async def execute(
        self, arguments: dict[str, Any], context: ToolContext
    ) -> ToolResult:
        subject = context.user_id if context.scope.type == "group" else None
        memories = await self._store.list_memories(
            context.scope, limit=1000, subject_user_id=subject
        )
        return ToolResult(
            True,
            f"当前会话中与当前用户相关的活跃长期记忆共 {len(memories)} 条。",
        )
