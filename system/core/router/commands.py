#!/usr/bin/env python3
# Inari · 命令前缀与参数解析；不依赖具体聊天协议
# 文件：system/core/router/commands.py
# 版本：随 Inari 仓库统一管理
# 依赖：无
# 联动：被 core.router.router 导入
# 层级：L1 — 协议无关内核
"""命令前缀与参数解析；不依赖具体聊天协议。"""

from __future__ import annotations

FORGET_PHRASES = frozenset({"忘掉我", "忘记我"})
CHECKED_COMMANDS = frozenset(
    {"ping", "help", "whoami", "memory", "remember", "forget", "forget-all", "correct", "approve", "approvals", "deny"}
)


# ============================================================================
# 1. 主要实现
# ============================================================================
def parse_command(
    text: str, prefixes: tuple[str, ...]
) -> tuple[str, tuple[str, ...]] | None:
    """返回 (command, args)；无命令前缀时返回 None。

    带前缀但没有命令名时返回 ("", ())，由 router 归入 ignore。
    """

    stripped = text.strip()
    matched = next(
        (prefix for prefix in sorted(prefixes, key=len, reverse=True) if stripped.startswith(prefix)),
        None,
    )
    if matched is None:
        return None
    remainder = stripped[len(matched):].lstrip()
    if not remainder:
        return "", ()
    parts = remainder.split()
    return parts[0].lower(), tuple(parts[1:])
