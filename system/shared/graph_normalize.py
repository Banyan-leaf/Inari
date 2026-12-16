#!/usr/bin/env python3
# Inari · 实体名称归一化：NFKC + 小写 + 去掉空白与标点
# 文件：system/shared/graph_normalize.py
# 版本：随 Inari 仓库统一管理
# 依赖：re, unicodedata
# 联动：被 adapters.driven.persistence.postgres_graph 导入
# 层级：Shared — 配置与公共设施
"""实体名称归一化：NFKC + 小写 + 去掉空白与标点。"""

from __future__ import annotations

import re
import unicodedata

_SEPARATORS = re.compile(r"[\s\W_]+", re.UNICODE)


# ============================================================================
# 1. 主要实现
# ============================================================================
def normalize_entity_name(text: str) -> str:
    """normalize_entity_name：实现实体名称归一化：NFKC + 小写 + 去掉空白与标点对应逻辑。

    Args:
        text: 文本内容。（str）

    Returns:
        str。
    """
    normalized = unicodedata.normalize("NFKC", text).strip().lower()
    return _SEPARATORS.sub("", normalized)
