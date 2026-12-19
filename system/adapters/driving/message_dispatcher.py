#!/usr/bin/env python3
# Inari · 框架无关消息分发：把标准 InboundRoute 交给 router / ChatUnit / 命令处理
# 文件：system/adapters/driving/message_dispatcher.py
# 版本：随 Inari 仓库统一管理
# 依赖：core.router, core.utils.text, ports.chat, ports.chat_module, ports.memory, ports.memory_admin, ports.profile, ports.tools, shared.settings
# 联动：被 AstrBot 插件导入
# 层级：Adapter — Driving / message
"""框架无关消息分发：AstrBot 插件只负责把平台事件翻译成 InboundRoute。"""

from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import Any

from core.router import RouteDecision, Router
from core.router.models import InboundRoute
from ports.chat import ActorIdentity, ChatRequest, ChatResponder
from ports.chat_module import ChatScenario
from ports.memory import MemoryScope
from ports.memory_admin import MemoryAdmin, MemoryCommandRequest
from ports.profile import ProfileServicePort
from ports.tools import ToolApprovalAdmin
from shared.settings import M0Settings

BASE_HELP_TEXT = (
    "Inari\n"
    "/ping 检查连通性\n"
    "/help 查看帮助\n"
    "/whoami 查看当前识别身份\n"
    "{memory_help}"
    "群聊：@机器人 或引用机器人消息触发；私聊：直接发送。"
)
MEMORY_HELP_TEXT = (
    "/memory 查看关于你的长期记忆（含记忆 ID）\n"
    "/remember <内容> 直接记住一条内容\n"
    "/forget <记忆ID前8位或关键词> 忘掉指定记忆；/forget me 清空你的全部记忆\n"
    "/correct <记忆ID前8位> <新内容> 更正一条记忆，并同步向量和图谱\n"
)

ScopeSender = Callable[[str, str], Awaitable[bool]]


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
        send_to_scope: ScopeSender | None = None,
    ) -> None:
        self._responder = responder
        self._settings = settings
        self._memory_admin = memory_admin
        self._tool_admin = tool_admin
        self._chat_module = chat_module
        self._profile_provider = profile_provider
        self._send_to_scope = send_to_scope
        self._router = Router(
            command_prefixes=settings.command_prefixes,
            memory_enabled=memory_admin is not None,
            approval_enabled=tool_admin is not None,
        )

    @staticmethod
    def _command_request(route: InboundRoute) -> MemoryCommandRequest:
        return MemoryCommandRequest(scope=route.scope, user_id=route.user_id)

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
            reply = await self._responder.respond(request)
            return [reply]
        return await self._dispatch_command(decision, route)

    async def _dispatch_command(
        self, decision: RouteDecision, route: InboundRoute
    ) -> list[str]:
        command = decision.command
        arguments = decision.arguments
        is_admin = route.is_admin
        if command == "ping":
            return ["pong"]
        if command == "help":
            return [
                BASE_HELP_TEXT.format(
                    memory_help=MEMORY_HELP_TEXT if self._memory_admin is not None else ""
                )
            ]
        if command == "whoami":
            profile = self._profile_provider() if self._profile_provider else None
            if profile is None:
                return ["身份服务暂未就绪。"]
            group_id = route.scope.split(":", 1)[1] if route.is_group else None
            info = await profile.whoami(
                platform="qq", user_id=route.user_id, group_id=group_id
            )
            lines = ["当前识别身份：", f"QQ：{info.user_id}"]
            if info.group_id:
                lines.append(f"当前群：{info.group_id}")
                lines.append(f"群名片：{info.card or '无'}")
            else:
                lines.append("会话：私聊")
            lines.extend(
                [
                    f"QQ 昵称：{info.nickname or '未记录'}",
                    f"显示名：{info.display_name}",
                    f"记忆归属：QQ {info.user_id}",
                ]
            )
            return ["\n".join(lines)]
        if command in {"memory", "remember", "forget", "forget_me", "forget_all", "correct"}:
            if self._memory_admin is None:
                return []
            request = self._command_request(route)
            if command == "memory":
                return [await self._memory_admin.show_memories(request)]
            if command == "remember":
                text = " ".join(arguments).strip()
                if not text:
                    return ["用法：/remember <要记住的内容>"]
                return [await self._memory_admin.remember(request, text)]
            if command == "correct":
                if len(arguments) < 2:
                    return ["用法：/correct <记忆ID前8位> <新内容>"]
                return [
                    await self._memory_admin.correct(
                        request, arguments[0], " ".join(arguments[1:])
                    )
                ]
            if command == "forget":
                usage = " ".join(arguments).strip()
                if not usage or usage.lower() in ("me", "我"):
                    return [await self._memory_admin.forget_me(request)]
                return [await self._memory_admin.forget_matching(request, usage)]
            if command == "forget_me":
                return [await self._memory_admin.forget_me(request)]
            if command == "forget_all" and is_admin:
                return [await self._memory_admin.forget_scope(request)]
            return []
        if command == "approvals":
            if self._tool_admin is None:
                return []
            return [await self._tool_admin.list_all_approvals()]
        if command == "approve":
            approval_id = arguments[0] if arguments else ""
            if not approval_id:
                return ["用法：/approve <审批编号> [确认码]"]
            if self._tool_admin is None:
                return []
            confirmation_code = arguments[1] if len(arguments) > 1 else None
            result = await self._tool_admin.approve_tool_with_resume(
                approval_id, route.user_id, confirmation_code
            )
            replies = [result.reply]
            if result.resume_request is not None:
                resume = result.resume_request
                try:
                    resumed = await self._responder.respond(resume)
                    if self._send_to_scope is not None:
                        await self._send_to_scope(resume.scope, resumed)
                except Exception:  # noqa: BLE001 - resume failure is reported in-channel
                    replies.append("自动续跑失败，请让用户重新发起相同请求。")
            return replies
        if command == "deny":
            approval_id = arguments[0] if arguments else ""
            if not approval_id:
                return ["用法：/deny <审批编号>"]
            if self._tool_admin is None:
                return []
            return [await self._tool_admin.deny_tool(approval_id, route.user_id)]
        return []
