#!/usr/bin/env python3
"""首次启动时为 AstrBot 写入 aiocqhttp 反向 WebSocket 平台配置。"""

from __future__ import annotations

import json
import os
from pathlib import Path

DATA_DIR = Path(os.environ.get("ASTRBOT_ROOT", "/AstrBot")) / "data"
CONFIG_PATH = DATA_DIR / "cmd_config.json"


def main() -> None:
    if CONFIG_PATH.exists():
        return
    token = os.environ.get("ONEBOT_ACCESS_TOKEN", "").strip()
    config = {
        "config_version": 6,
        "platform": [
            {
                "id": "qq_snowluma",
                "type": "aiocqhttp",
                "enable": True,
                "ws_reverse_host": "0.0.0.0",
                "ws_reverse_port": 6199,
                "ws_reverse_token": token,
            }
        ],
        "wake_prefix": [],
        "platform_settings": {
            "unique_session": False,
            "reply_with_mention": False,
            "reply_with_quote": False,
            "segmented_reply": {"enable": False},
        },
    }
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    CONFIG_PATH.write_text(json.dumps(config, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    main()
