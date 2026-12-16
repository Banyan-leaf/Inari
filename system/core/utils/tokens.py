"""轻量 token 估算。"""

from __future__ import annotations

import math


def estimate_tokens(text: str) -> int:
    """CJK 字符约 1 token，其他字符按 4 字符 1 token。"""

    if not text:
        return 0
    cjk = sum(1 for char in text if ord(char) > 0x2E80)
    other = len(text) - cjk
    return max(1, cjk + math.ceil(other / 4))
