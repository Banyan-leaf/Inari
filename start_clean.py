#!/usr/bin/env python3
# Inari · Inari 根级唯一入口
# 文件：start_clean.py
# 版本：随 Inari 仓库统一管理
# 依赖：composition.bootstrap, pathlib, sys
# 联动：无直接导入方
# 层级：Entry — 根级入口
"""Inari 根级唯一入口。

把 `system/` 作为 sys.path 锚点后，交给 composition 层完成装配与启动。
"""

from __future__ import annotations

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
SYSTEM = ROOT / "system"
if str(SYSTEM) not in sys.path:
    sys.path.insert(0, str(SYSTEM))


# ============================================================================
# 1. 主要实现
# ============================================================================
def main() -> None:
    """main：实现Inari 根级唯一入口对应逻辑。

    Returns:
        None。
    """
    from composition.bootstrap import run

    run()


if __name__ == "__main__":
    main()
