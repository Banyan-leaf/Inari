#!/usr/bin/env python3
# Inari · 路由器输入/输出契约；与 OneBot/NoneBot 类型无关
# 文件：system/core/router/models.py
# 版本：随 Inari 仓库统一管理
# 依赖：dataclasses
# 联动：被 adapters.driving.onebot.addressing, core.router, core.router.router, tests.unit.test_architecture 导入
# 层级：L1 — 协议无关内核
"""路由器输入/输出契约；与 OneBot/NoneBot 类型无关。"""

from __future__ import annotations

from dataclasses import dataclass, field


# ============================================================================
# 1. 主要实现
# ============================================================================
@dataclass(frozen=True, slots=True)
class InboundRoute:
    """已由适配器解析的协议无关入站消息。"""

    scope: str
    user_id: str
    text: str
    is_admin: bool = False
    is_group: bool = False
    mentioned_bot: bool = False
    reply_to_bot: bool = False
    from_self: bool = False
    display_name: str | None = None
    group_card: str | None = None
    nickname: str | None = None


@dataclass(frozen=True, slots=True)
class RouteDecision:
    """路由结果：chat / command / memory / approval / ignore。"""

    kind: str
    command: str | None = None
    arguments: tuple[str, ...] = field(default_factory=tuple)
    route: InboundRoute | None = None
    reason: str | None = None
