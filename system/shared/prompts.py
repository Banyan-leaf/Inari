#!/usr/bin/env python3
# Inari · 系统提示词文件加载
# 文件：system/shared/prompts.py
# 版本：随 Inari 仓库统一管理
# 依赖：pathlib
# 联动：被 composition.bootstrap, scripts.backfill_graph, scripts.rebuild_graph_projection, tests.integration.test_chat_flow 导入
# 层级：Shared — 配置与公共设施
"""系统提示词文件加载。"""

from __future__ import annotations

from pathlib import Path

PROMPTS_DIR = Path(__file__).resolve().parents[1] / "config" / "prompts"


# ============================================================================
# 1. 主要实现
# ============================================================================
def load_prompt(name: str) -> str:
    """load_prompt：实现系统提示词文件加载对应逻辑。

    Args:
        name: 名称。（str）

    Returns:
        str。
    """
    path = PROMPTS_DIR / name
    text = path.read_text(encoding="utf-8").strip()
    if not text:
        raise RuntimeError(f"prompt file is empty: {name}")
    return text
