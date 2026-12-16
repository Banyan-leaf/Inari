#!/usr/bin/env python3
# Inari · OneBot v11 入站事件适配层：只负责协议翻译与执行 core/router 决策
# 文件：system/adapters/driving/onebot/handlers.py
# 版本：随 Inari 仓库统一管理
# 依赖：adapters.driving.onebot.addressing, core.router, core.utils.text, nonebot, nonebot.adapters.onebot.v11, ports.chat, ports.chat_module, ports.memory, ports.memory_admin, ports.profile, ports.tools 等
# 联动：被 composition.bootstrap, tests.unit.test_llm_and_extraction 导入
# 层级：Adapter — Driving / onebot
"""OneBot v11 入站事件适配层：只负责协议翻译与执行 core/router 决策。"""

from __future__ import annotations

from typing import Any, Callable

from nonebot import on_message
from nonebot.adapters.onebot.v11 import (
    Bot,
    MessageEvent,
    MessageSegment,
)

from core.router import RouteDecision, Router
from core.utils.text import split_reply_text
from ports.chat import ActorIdentity, ChatRequest, ChatResponder
from ports.memory import MemoryScope
from ports.memory_admin import MemoryAdmin, MemoryCommandRequest
from ports.chat_module import ChatScenario
from ports.profile import ProfileServicePort
from ports.tools import ToolApprovalAdmin
from shared.settings import M0Settings

from .addressing import RecentSentMessages, build_inbound_route, scope_for_event

BASE_HELP_TEXT = (
    "Inari\n"
    "/ping 检查连通性\n"
    "/help 查看帮助\n"
    "/whoami 查看当前识别身份\n"
    "{memory_help}"
    "群聊：@机器人 或引用机器人消息触发；私聊：直接发送。"
)
MEMORY_HELP_TEXT = (
    "/memory 查看关于你的长期记忆\n"
    "/forget me 忘掉关于你的长期记忆（也可直接说“忘掉我”）\n"
)
# ============================================================================
# 1. 主要实现
# ============================================================================
def _command_request(event: MessageEvent) -> MemoryCommandRequest:
    """_command_request：OneBot v11 入站事件适配层：只负责协议翻译与执行 core/router 决策的内部辅助操作。

    Args:
        event: 参数。（MessageEvent）

    Returns:
        MemoryCommandRequest。
    """
    return MemoryCommandRequest(scope=scope_for_event(event), user_id=str(event.user_id))


def register_onebot_handlers(
    responder: ChatResponder,
    settings: M0Settings,
    memory_admin: MemoryAdmin | None = None,
    tool_admin: ToolApprovalAdmin | None = None,
    chat_module: ChatScenario | None = None,
    profile_provider: Callable[[], ProfileServicePort | None] | None = None,
) -> RecentSentMessages:
    """注册协议监听器，返回供后续查看的已发送消息缓存。"""

    if chat_module is None:
        raise ValueError("chat_module is required")
    sent_messages = RecentSentMessages()

    router = Router(
        command_prefixes=settings.command_prefixes,
        memory_enabled=memory_admin is not None,
        approval_enabled=tool_admin is not None,
    )

    async def send_text(bot: Bot, event: MessageEvent, text: str) -> None:
        result: Any = await bot.send(event, MessageSegment.text(text))
        if isinstance(result, dict):
            message_id = result.get("message_id")
            if isinstance(message_id, int):
                sent_messages.add(message_id)

    async def send_reply(bot: Bot, event: MessageEvent, text: str) -> None:
        for chunk in split_reply_text(text):
            await send_text(bot, event, chunk)

    async def send_to_scope(bot: Bot, scope: str, text: str) -> None:
        try:
            parsed = MemoryScope.parse(scope)
            target_id = int(parsed.id)
        except (ValueError, TypeError):
            return
        for chunk in split_reply_text(text):
            params: dict[str, Any] = {
                "message_type": parsed.type,
                "message": chunk,
            }
            if parsed.type == "group":
                params["group_id"] = target_id
            else:
                params["user_id"] = target_id
            await bot.call_api("send_msg", **params)

    help_text = BASE_HELP_TEXT.format(
        memory_help=MEMORY_HELP_TEXT if memory_admin is not None else ""
    )

    async def dispatch_command(
        decision: RouteDecision, bot: Bot, event: MessageEvent
    ) -> None:
        command = decision.command
        arguments = decision.arguments
        route = decision.route
        if command == "ping":
            await send_text(bot, event, "pong")
            return
        if command == "help":
            await send_text(bot, event, help_text)
            return
        if command == "whoami":
            profile = profile_provider() if profile_provider else None
            if profile is None or route is None:
                await send_text(bot, event, "身份服务暂未就绪。")
                return
            group_id = route.scope.split(":", 1)[1] if route.is_group else None
            info = await profile.whoami(
                platform="qq", user_id=route.user_id, group_id=group_id
            )
            lines = [
                "当前识别身份：",
                f"QQ：{info.user_id}",
            ]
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
            await send_text(bot, event, "\n".join(lines))
            return
        if command == "memory":
            if memory_admin is not None:
                reply = await memory_admin.show_memories(_command_request(event))
                await send_reply(bot, event, reply)
            return
        if command == "forget":
            usage = " ".join(arguments).strip().lower()
            if usage not in ("", "me", "我"):
                await send_text(bot, event, "用法：/forget me")
                return
            if memory_admin is not None:
                reply = await memory_admin.forget_me(_command_request(event))
                await send_reply(bot, event, reply)
            return
        if command == "forget_me":
            if memory_admin is not None:
                reply = await memory_admin.forget_me(_command_request(event))
                await send_reply(bot, event, reply)
            return
        if command == "forget_all":
            if memory_admin is not None and route is not None and route.is_admin:
                reply = await memory_admin.forget_scope(_command_request(event))
                await send_reply(bot, event, reply)
            return
        if command == "approvals":
            if tool_admin is not None:
                reply = await tool_admin.list_all_approvals()
                await send_reply(bot, event, reply)
            return
        if command == "approve":
            approval_id = arguments[0] if arguments else ""
            if not approval_id:
                await send_text(bot, event, "用法：/approve <审批编号> [确认码]")
                return
            if tool_admin is None:
                return
            confirmation_code = arguments[1] if len(arguments) > 1 else None
            decision_result = await tool_admin.approve_tool_with_resume(
                approval_id, str(event.user_id), confirmation_code
            )
            await send_reply(bot, event, decision_result.reply)
            if decision_result.resume_request is not None:
                try:
                    resumed_reply = await responder.respond(decision_result.resume_request)
                    await send_to_scope(
                        bot, decision_result.resume_request.scope, resumed_reply
                    )
                except Exception:
                    await send_text(
                        bot,
                        event,
                        "自动续跑失败，请让用户重新发起相同请求。",
                    )
            return
        if command == "deny":
            approval_id = arguments[0] if arguments else ""
            if not approval_id:
                await send_text(bot, event, "用法：/deny <审批编号>")
                return
            if tool_admin is not None:
                reply = await tool_admin.deny_tool(approval_id, str(event.user_id))
                await send_reply(bot, event, reply)

    message_handler = on_message(priority=5, block=True)

    @message_handler.handle()
    async def handle_message(bot: Bot, event: MessageEvent) -> None:
        route = build_inbound_route(
            event,
            sent_messages,
            is_admin=str(event.user_id) in settings.superusers,
        )
        profile = profile_provider() if profile_provider else None
        if profile is not None and not route.from_self:
            group_id = route.scope.split(":", 1)[1] if route.is_group else None
            await profile.observe(
                platform="qq",
                user_id=route.user_id,
                group_id=group_id,
                card=route.group_card,
                nickname=route.nickname,
            )
        decision = router.route(route)
        if decision.kind == "ignore":
            return
        if decision.kind == "chat":
            text = route.text.strip()
            if not text:
                return
            identity = ActorIdentity(
                platform="qq",
                user_id=route.user_id,
                display_name=route.display_name,
            )
            request = ChatRequest(
                scope=route.scope,
                user_id=route.user_id,
                text=text,
                source_msg_id=event.message_id,
                is_admin=route.is_admin,
                identity=identity,
            )

            async def deliver(reply: str) -> None:
                await send_reply(bot, event, reply)

            chat_module.submit(request, deliver, is_group=route.is_group)
            return
        await dispatch_command(decision, bot, event)

    return sent_messages
