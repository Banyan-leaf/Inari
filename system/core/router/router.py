#!/usr/bin/env python3
# Inari · 协议无关的入站路由器
# 文件：system/core/router/router.py
# 版本：随 Inari 仓库统一管理
# 依赖：core.router.commands, core.router.models
# 联动：被 core.router 导入
# 层级：L1 — 协议无关内核
"""协议无关的入站路由器。"""

from __future__ import annotations

from core.router.commands import FORGET_PHRASES, parse_command
from core.router.models import InboundRoute, RouteDecision


# ============================================================================
# 1. 主要实现
# ============================================================================
class Router:
    """Router：协议无关的入站路由器。"""
    def __init__(
        self,
        *,
        command_prefixes: tuple[str, ...] = ("/",),
        memory_enabled: bool = True,
        approval_enabled: bool = True,
    ) -> None:
        """初始化实例。"""
        self._prefixes = tuple(command_prefixes or ("/",))
        self._memory_enabled = memory_enabled
        self._approval_enabled = approval_enabled

    @staticmethod
    def should_respond(route: InboundRoute) -> bool:
        """should_respond：实现协议无关的入站路由器对应逻辑。

        Args:
            route: 参数。（InboundRoute）

        Returns:
            bool。
        """
        if route.from_self:
            return False
        if not route.is_group:
            return True
        return bool(route.mentioned_bot or route.reply_to_bot)

    def route(self, inbound: InboundRoute) -> RouteDecision:
        """route：实现协议无关的入站路由器对应逻辑。

        Args:
            inbound: 参数。（InboundRoute）

        Returns:
            RouteDecision。
        """
        if not self.should_respond(inbound):
            return RouteDecision(kind="ignore", route=inbound, reason="not_addressed")
        text = inbound.text.strip()
        if not text:
            return RouteDecision(kind="ignore", route=inbound, reason="empty")

        parsed = parse_command(text, self._prefixes)
        if parsed is not None:
            command, arguments = parsed
            if command in {"ping", "help", "whoami"}:
                return RouteDecision(
                    kind="command",
                    command=command,
                    arguments=arguments,
                    route=inbound,
                )
            if self._memory_enabled:
                if command == "memory":
                    return RouteDecision(
                        kind="memory", command="memory", arguments=arguments, route=inbound
                    )
                if command == "forget":
                    return RouteDecision(
                        kind="memory", command="forget", arguments=arguments, route=inbound
                    )
                if command in {"remember", "correct"}:
                    return RouteDecision(
                        kind="memory", command=command, arguments=arguments, route=inbound
                    )
                if command == "forget-all" and inbound.is_admin:
                    return RouteDecision(
                        kind="memory", command="forget_all", arguments=arguments, route=inbound
                    )
                if command == "forget-all":
                    return RouteDecision(kind="ignore", route=inbound, reason="admin_only")
            if self._approval_enabled and command in {"approve", "approvals", "deny"}:
                if inbound.is_admin:
                    return RouteDecision(
                        kind="approval",
                        command=command,
                        arguments=arguments,
                        route=inbound,
                    )
                return RouteDecision(kind="ignore", route=inbound, reason="admin_only")
            return RouteDecision(kind="ignore", route=inbound, reason="unknown_command")

        if self._memory_enabled and text in FORGET_PHRASES:
            return RouteDecision(
                kind="memory", command="forget_me", arguments=(), route=inbound
            )
        return RouteDecision(kind="chat", route=inbound)
