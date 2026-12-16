#!/usr/bin/env python3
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


def main() -> None:
    from composition.bootstrap import run

    run()


if __name__ == "__main__":
    main()
