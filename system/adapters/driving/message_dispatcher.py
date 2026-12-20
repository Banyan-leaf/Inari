#!/usr/bin/env python3
# Inari · 框架无关消息分发：把标准 InboundRoute 交给 router / ChatUnit / 命令处理
# 文件：system/adapters/driving/message_dispatcher.py
# 版本：随 Inari 仓库统一管理
# 依赖：core.router, core.utils.text, ports.chat, ports.chat_module, ports.memory, ports.memory_admin, ports.profile, ports.tools, shared.settings
# 联动：被 AstrBot 插件导入
# 层级：Adapter — Driving / message
"""框架无关消息分发：AstrBot 插件只负责把平台事件翻译成 InboundRoute。"""

from __future__ import annotations

from collections.abc import Callable

from core.router import Router
from core.router.models import InboundRoute
from ports.chat import ActorIdentity, ChatRequest, ChatResponder
from ports.chat_module import ChatScenario
from ports.command_scenario import CommandScenario
from ports.memory_admin import MemoryAdmin
from ports.profile import ProfileServicePort
from ports.tools import ToolApprovalAdmin
from shared.settings import M0Settings

class MessageDispatcher:
    """处理单条已标准化的入站消息，返回应发送回来源会话的文本列表。"""

    def __init__(
        self,
        responder: ChatResponder,
        settings: M0Settings,
        *,
        memory_admin: MemoryAdmin | None = None,
        tool_admin: ToolApprovalAdmin | None = None,
        chat_module: ChatScenario | None = None,
        profile_provider: Callable[[], ProfileServicePort | None] | None = None,
        command_scenario: CommandScenario | None = None,
    ) -> None:
        self._responder = responder
        self._chat_module = chat_module
        self._profile_provider = profile_provider
        self._command_scenario = command_scenario
        self._router = Router(
            command_prefixes=settings.command_prefixes,
            memory_enabled=memory_admin is not None,
            approval_enabled=tool_admin is not None,
        )

    async def _observe(self, route: InboundRoute) -> None:
        profile = self._profile_provider() if self._profile_provider else None
        if profile is None or route.from_self:
            return
        group_id = route.scope.split(":", 1)[1] if route.is_group else None
        await profile.observe(
            platform="qq",
            user_id=route.user_id,
            group_id=group_id,
            card=route.group_card,
            nickname=route.nickname,
        )

    async def handle(
        self, route: InboundRoute, *, source_msg_id: int | None = None
    ) -> list[str]:
        """处理一条入站消息；返回值由接入层负责发送到来源会话。"""

        await self._observe(route)
        decision = self._router.route(route)
        if decision.kind == "ignore":
            return []
        if decision.kind == "chat":
            text = route.text.strip()
            if not text:
                return []
            identity = ActorIdentity(
                platform="qq",
                user_id=route.user_id,
                display_name=route.display_name,
            )
            request = ChatRequest(
                scope=route.scope,
                user_id=route.user_id,
                text=text,
                source_msg_id=source_msg_id,
                is_admin=route.is_admin,
                identity=identity,
            )
            if self._chat_module is not None:
                reply = await self._chat_module.respond(
                    request, is_group=route.is_group
                )
            else:
                reply = await self._responder.respond(request)
            return [reply] if reply is not None else []
        if self._command_scenario is None:
            raise RuntimeError("command scenario is not configured")
        return await self._command_scenario.dispatch(decision, route)
