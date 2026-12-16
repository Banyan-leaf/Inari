#!/usr/bin/env python3
# Inari · 协议无关的纯文本回复切段
# 文件：system/core/utils/text.py
# 版本：随 Inari 仓库统一管理
# 依赖：html
# 联动：被 adapters.driven.messaging.onebot, adapters.driving.onebot.addressing, adapters.driving.onebot.handlers, core.dialog.builder, core.utils, tests.unit.test_context_pipeline 等 导入
# 层级：L1 — 协议无关内核
"""协议无关的纯文本回复切段。"""

from __future__ import annotations

MAX_PLAIN_TEXT_CHARS = 1000


# ============================================================================
# 1. 主要实现
# ============================================================================
def split_reply_text(text: str, limit: int = MAX_PLAIN_TEXT_CHARS) -> list[str]:
    """把长回复切成 QQ 友好的短段落，优先在换行处切分。"""

    remaining = text.strip()
    if not remaining:
        return []
    chunks: list[str] = []
    while len(remaining) > limit:
        cut = remaining.rfind("\n", 0, limit + 1)
        if cut < limit // 2:
            cut = limit
        chunk = remaining[:cut].strip()
        if chunk:
            chunks.append(chunk)
        remaining = remaining[cut:].strip()
    if remaining:
        chunks.append(remaining)
    return chunks


def normalize_display_name(value: object, max_chars: int = 64) -> str:
    """规范化平台昵称/群名片为纯文本；不作为身份键。"""

    if value is None:
        return ""
    text = " ".join(str(value).split())
    if len(text) > max_chars:
        text = text[: max_chars - 1].rstrip() + "…"
    return text


def clean_display_name(value: object, max_chars: int = 64) -> str:
    """为 prompt/XML 输出转义后的显示名。"""

    import html

    return html.escape(normalize_display_name(value, max_chars), quote=True)


def display_name_for(
    *,
    card: object,
    nickname: object,
    user_id: str,
    is_group: bool,
) -> str:
    """群聊优先群名片；回退 QQ 昵称；再回退 QQ 号。"""

    raw = (card if is_group and card else None) or nickname or f"QQ{user_id}"
    return normalize_display_name(raw)
