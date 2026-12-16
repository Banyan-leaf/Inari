"""系统提示词文件加载。"""

from __future__ import annotations

from pathlib import Path

PROMPTS_DIR = Path(__file__).resolve().parents[1] / "config" / "prompts"


def load_prompt(name: str) -> str:
    path = PROMPTS_DIR / name
    text = path.read_text(encoding="utf-8").strip()
    if not text:
        raise RuntimeError(f"prompt file is empty: {name}")
    return text
