#!/usr/bin/env python3
# Inari · 对话端口：领域层只依赖这里的抽象，不依赖 OneBot/NoneBot
# 文件：system/ports/chat.py
# 版本：随 Inari 仓库统一管理
# 依赖：dataclasses, typing
# 联动：被 adapters.driving.onebot.handlers, composition.runtime, core.dialog.builder, core.tool_calling.runner, ports.chat_module, ports.db.tools, tests.integration.test_chat_flow 等 导入
# 层级：L0 — Ports
"""对话端口：领域层只依赖这里的抽象，不依赖 OneBot/NoneBot。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Protocol


# ============================================================================
# 1. 主要实现
# ============================================================================
@dataclass(frozen=True, slots=True)
class ActorIdentity:
    """平台身份：QQ 号是主键，display_name 只用于展示。"""

    platform: str
    user_id: str
    display_name: str | None = None


@dataclass(frozen=True, slots=True)
class ChatRequest:
    """一次进入对话核心的标准化请求。"""

    scope: str
    user_id: str
    text: str
    source_msg_id: int | None = None
    is_admin: bool = False
    identity: ActorIdentity | None = None


class ChatResponder(Protocol):
    """Chat Core 的最小应答接口。"""

    async def respond(self, request: ChatRequest) -> str:
        """返回要发送给用户的纯文本回复。"""
        ...
