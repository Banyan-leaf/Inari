#!/usr/bin/env python3
# Inari · M3 内置只读工具；更多工具后续通过 MCP Manager 注册
# 文件：system/units/ToolUnit/builtin.py
# 版本：随 Inari 仓库统一管理
# 依赖：datetime, ports.memory, ports.tools, typing
# 联动：被 composition.runtime, tests.integration.test_chat_flow, tests.unit.test_tools 导入
# 层级：L2 — 业务单元
"""M3 内置只读工具；更多工具后续通过 MCP Manager 注册。"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from typing import Any

from ports.memory import MemoryScope, MemoryStore
from ports.tools import ToolContext, ToolExample, ToolManifest, ToolResult

_NO_ARG_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {},
    "additionalProperties": False,
}
_SHANGHAI_TZ = timezone(timedelta(hours=8))


# ============================================================================
# 1. 主要实现
# ============================================================================
class CurrentTimeTool:
    """CurrentTimeTool：M3 内置只读工具；更多工具后续通过 MCP Manager 注册。"""
    manifest = ToolManifest(
        name="get_current_time",
        description="获取当前北京时间（Asia/Shanghai），无需参数。",
        parameters=_NO_ARG_SCHEMA,
        risk="read",
        category="time",
        tags=("time", "clock", "现在几点", "当前时间", "北京时间", "日期"),
        when_to_use="用户询问现在几点、今天日期、星期或需要当前北京时间作为时间基准时使用。",
        when_not_to_use="用户要查询历史事件时间、日程安排、闹钟或未来时间推测时不要使用。",
        returns="Asia/Shanghai 时区当前日期时间字符串，格式为 YYYY-MM-DD HH:MM:SS (Asia/Shanghai)。",
        examples=(ToolExample("现在几点了", {}),),
    )

    async def execute(
        self, arguments: dict[str, Any], context: ToolContext
    ) -> ToolResult:
        """execute：实现M3 内置只读工具；更多工具后续通过 MCP Manager 注册对应逻辑。

        Args:
            arguments: 参数对象。（dict[str, Any]）
            context: 调用上下文。（ToolContext）

        Returns:
            ToolResult。
        """
        now = datetime.now(_SHANGHAI_TZ)
        return ToolResult(
            True,
            now.strftime("%Y-%m-%d %H:%M:%S (Asia/Shanghai)"),
        )


class EchoTextTool:
    """EchoTextTool：M3 内置只读工具；更多工具后续通过 MCP Manager 注册。"""
    manifest = ToolManifest(
        name="echo_text",
        description="原样回显给定文本，用于确认工具调用链路。",
        parameters={
            "type": "object",
            "properties": {
                "text": {
                    "type": "string",
                    "minLength": 1,
                    "maxLength": 500,
                    "description": "需要原样回显的文本。",
                }
            },
            "required": ["text"],
            "additionalProperties": False,
        },
        risk="read",
        category="diagnostics",
        tags=("echo", "debug", "测试工具", "回显", "链路检查"),
        when_to_use="需要验证工具调用链路、回显指定文本或测试工具参数时使用。",
        when_not_to_use="不要把回显当作信息检索、改写或正式内容生成工具。",
        returns="与输入 text 字段完全相同的文本。",
        examples=(ToolExample("用 echo_text 回显 hello", {"text": "hello"}),),
    )

    async def execute(
        self, arguments: dict[str, Any], context: ToolContext
    ) -> ToolResult:
        """execute：实现M3 内置只读工具；更多工具后续通过 MCP Manager 注册对应逻辑。

        Args:
            arguments: 参数对象。（dict[str, Any]）
            context: 调用上下文。（ToolContext）

        Returns:
            ToolResult。
        """
        return ToolResult(True, str(arguments["text"]))


class CountMemoriesTool:
    """CountMemoriesTool：M3 内置只读工具；更多工具后续通过 MCP Manager 注册。"""
    manifest = ToolManifest(
        name="count_my_memories",
        description="统计当前会话中与当前用户相关的活跃长期记忆数量，无需参数。",
        parameters=_NO_ARG_SCHEMA,
        risk="read",
        category="memory",
        tags=("memory", "count", "记忆数量", "长期记忆", "用户记忆"),
        when_to_use="用户询问自己有多少条长期记忆、当前记忆数量或检查记忆档案规模时使用。",
        when_not_to_use="用户要列出、读取或删除具体记忆内容时不要使用；使用 /memory 或 /forget 命令。",
        returns="当前 scope / 当前 QQ 的活跃长期记忆数量说明。",
        examples=(ToolExample("我有多少条长期记忆？", {}),),
    )

    def __init__(self, store: MemoryStore) -> None:
        """初始化实例。"""
        self._store = store

    async def execute(
        self, arguments: dict[str, Any], context: ToolContext
    ) -> ToolResult:
        """execute：实现M3 内置只读工具；更多工具后续通过 MCP Manager 注册对应逻辑。

        Args:
            arguments: 参数对象。（dict[str, Any]）
            context: 调用上下文。（ToolContext）

        Returns:
            ToolResult。
        """
        subject = context.user_id if context.scope.type == "group" else None
        memories = await self._store.list_memories(
            context.scope, limit=1000, subject_user_id=subject
        )
        return ToolResult(
            True,
            f"当前会话中与当前用户相关的活跃长期记忆共 {len(memories)} 条。",
        )
