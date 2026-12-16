#!/usr/bin/env python3
# Inari · 模型 JSON 输出解析：容忍代码围栏或前后少量说明文字
# 文件：system/shared/json_parse.py
# 版本：随 Inari 仓库统一管理
# 依赖：json, typing
# 联动：被 units.GraphUnit.extraction, units.MemoryUnit.extraction, units.MemoryUnit.query_rewrite 导入
# 层级：Shared — 配置与公共设施
"""模型 JSON 输出解析：容忍代码围栏或前后少量说明文字。"""

from __future__ import annotations

import json
from typing import Any


# ============================================================================
# 1. 主要实现
# ============================================================================
def parse_json_object(text: str) -> dict[str, Any]:
    """parse_json_object：实现模型 JSON 输出解析：容忍代码围栏或前后少量说明文字对应逻辑。

    Args:
        text: 文本内容。（str）

    Returns:
        dict[str, Any]。
    """
    cleaned = text.strip()
    if cleaned.startswith("```"):
        lines = cleaned.splitlines()
        if lines and lines[0].startswith("```"):
            lines = lines[1:]
        if lines and lines[-1].strip() == "```":
            lines = lines[:-1]
        cleaned = "\n".join(lines).strip()

    try:
        data = json.loads(cleaned)
    except json.JSONDecodeError:
        start = cleaned.find("{")
        end = cleaned.rfind("}")
        if start < 0 or end <= start:
            raise
        data = json.loads(cleaned[start : end + 1])

    if not isinstance(data, dict):
        raise ValueError("JSON object expected")
    return data
