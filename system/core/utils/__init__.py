#!/usr/bin/env python3
# Inari · 跨单元纯函数工具
# 文件：system/core/utils/__init__.py
# 版本：随 Inari 仓库统一管理
# 依赖：core.utils.text, core.utils.tokens
# 联动：被 adapters.driven.messaging.onebot, adapters.driving.onebot.addressing, adapters.driving.onebot.handlers, core.context.memory_builder, core.dialog.builder 等 导入
# 层级：L1 — 协议无关内核
"""跨单元纯函数工具。"""
from core.utils.text import (
    MAX_PLAIN_TEXT_CHARS,
    clean_display_name,
    display_name_for,
    normalize_display_name,
    split_reply_text,
)
from core.utils.tokens import estimate_tokens

__all__ = [
    "MAX_PLAIN_TEXT_CHARS",
    "split_reply_text",
    "clean_display_name",
    "display_name_for",
    "normalize_display_name",
    "estimate_tokens",
]
