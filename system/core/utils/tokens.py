#!/usr/bin/env python3
# Inari · 轻量 token 估算
# 文件：system/core/utils/tokens.py
# 版本：随 Inari 仓库统一管理
# 依赖：math
# 联动：被 core.context.memory_builder, core.utils 导入
# 层级：L1 — 协议无关内核
"""轻量 token 估算。"""

from __future__ import annotations

import math


# ============================================================================
# 1. 主要实现
# ============================================================================
def estimate_tokens(text: str) -> int:
    """CJK 字符约 1 token，其他字符按 4 字符 1 token。"""

    if not text:
        return 0
    cjk = sum(1 for char in text if ord(char) > 0x2E80)
    other = len(text) - cjk
    return max(1, cjk + math.ceil(other / 4))
