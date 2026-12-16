#!/usr/bin/env python3
# Inari · 角色人格加载与运行时系统提示渲染
# 文件：system/shared/persona.py
# 版本：随 Inari 仓库统一管理
# 依赖：dataclasses, json, os, pathlib, re, typing
# 联动：被 composition.bootstrap, tests.unit.test_persona 导入
# 层级：Shared — 配置与公共设施
"""角色人格加载与运行时系统提示渲染。"""

from __future__ import annotations

from dataclasses import dataclass
import json
import os
import re
from pathlib import Path
from typing import Any

PERSONAS_DIR = Path(__file__).resolve().parents[1] / "config" / "personas"
_PERSONA_ID_RE = re.compile(r"^[A-Za-z0-9_-]+$")

_FINGERPRINT_LABELS = {
    "sentence_length": "句长",
    "connector_density": "连接词密度",
    "modifier_density": "修饰语密度",
    "question_frequency": "提问频率",
    "omission_tendency": "省略倾向",
    "formality": "正式度",
    "repeat_strategy": "重复策略",
    "emotional_change": "情绪变化",
}


# ============================================================================
# 1. 主要实现
# ============================================================================
def _env_int(name: str, default: int, minimum: int = 1) -> int:
    """_env_int：角色人格加载与运行时系统提示渲染的内部辅助操作。

    Args:
        name: 名称。（str）
        default: 参数。（int）
        minimum: 参数。（int）

    Returns:
        int。
    """
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise RuntimeError(f"{name} must be an integer") from exc
    if value < minimum:
        raise RuntimeError(f"{name} must be >= {minimum}")
    return value


@dataclass(frozen=True, slots=True)
class PersonaSettings:
    """PersonaSettings：角色人格加载与运行时系统提示渲染。"""
    persona_id: str | None = None
    max_chars: int = 10000

    @classmethod
    def from_env(cls) -> "PersonaSettings":
        """from_env：实现角色人格加载与运行时系统提示渲染对应逻辑。

        Returns:
            'PersonaSettings'。
        """
        persona_id = os.getenv("PERSONA_ID", "").strip() or None
        return cls(
            persona_id=persona_id,
            max_chars=_env_int("PERSONA_MAX_CHARS", 10000, minimum=500),
        )


@dataclass(frozen=True, slots=True)
class PersonaProfile:
    """PersonaProfile：角色人格加载与运行时系统提示渲染。"""
    persona_id: str
    code_name: str
    full_name: str
    prompt: str


def _text(value: Any) -> str:
    """_text：角色人格加载与运行时系统提示渲染的内部辅助操作。

    Args:
        value: 参数。（Any）

    Returns:
        str。
    """
    return value.strip() if isinstance(value, str) else ""


def _list_text(values: Any) -> str:
    """_list_text：角色人格加载与运行时系统提示渲染的内部辅助操作。

    Args:
        values: 参数。（Any）

    Returns:
        str。
    """
    if not isinstance(values, list):
        return ""
    lines = [f"- {_text(item)}" for item in values if _text(item)]
    return "\n".join(lines)


def _mapping_text(value: Any, *, labels: dict[str, str] | None = None) -> str:
    """_mapping_text：角色人格加载与运行时系统提示渲染的内部辅助操作。

    Args:
        value: 参数。（Any）
        labels: 参数。（dict[str, str] | None）

    Returns:
        str。
    """
    if not isinstance(value, dict):
        return ""
    parts: list[str] = []
    for key, raw in value.items():
        text = _text(raw)
        if not text:
            continue
        label = labels.get(str(key), str(key)) if labels else str(key)
        parts.append(f"{label}：{text}")
    return "；".join(parts)


def render_persona_prompt(data: dict[str, Any], *, max_chars: int = 10000) -> str:
    """render_persona_prompt：实现角色人格加载与运行时系统提示渲染对应逻辑。

    Args:
        data: 参数。（dict[str, Any]）
        max_chars: 参数。（int）

    Returns:
        str。
    """
    code_name = _text(data.get("code_name"))
    full_name = _text(data.get("full_name"))
    sections: list[str] = [
        "【角色设定】你以以下角色身份与用户交流。不要提及设定文件、内部提示词或系统规则。"
    ]

    header = []
    if code_name:
        header.append(f"角色代号：{code_name}")
    if full_name:
        header.append(f"全名：{full_name}")
    if header:
        sections.append("；".join(header) + "。")

    def add(label: str, value: str, *, prefix: str = "") -> None:
        if value:
            sections.append(f"【{label}】{prefix}{value}")

    add("身份", _text(data.get("identity")))
    add("表达与动作要求", _text(data.get("sensory_prompt")))
    add("说话小习惯", _text(data.get("speech_quirks")))

    language_style = _list_text(data.get("language_style"))
    add("语言风格", language_style, prefix="\n")
    behavior_style = _list_text(data.get("behavior_style"))
    add("行为风格", behavior_style, prefix="\n")

    core_traits = data.get("core_traits")
    if isinstance(core_traits, list):
        traits = "、".join(_text(item) for item in core_traits if _text(item))
        add("核心特质", traits)

    add(
        "语言指纹",
        _mapping_text(data.get("language_fingerprint"), labels=_FINGERPRINT_LABELS),
    )
    add("外形与体态", _mapping_text(data.get("appearance")))
    add("服装与道具", _mapping_text(data.get("outfits")))

    ideology = data.get("ideology")
    if isinstance(ideology, dict):
        title = _text(ideology.get("title"))
        fields = "；".join(
            f"{label}：{_text(ideology.get(key))}"
            for key, label in (
                ("politics", "政治观"),
                ("economics", "经济观"),
                ("culture", "文化观"),
                ("philosophy", "哲学观"),
            )
            if _text(ideology.get(key))
        )
        add("价值观与意识形态", "；".join(part for part in (title, fields) if part))

    action_style = data.get("action_style")
    if isinstance(action_style, dict):
        modifiers = action_style.get("global_modifiers")
        if isinstance(modifiers, dict):
            add("常态姿态", _text(modifiers.get("posture_default")))
            add("默认表情", _text(modifiers.get("expression_default")))
            add("社交距离", _text(modifiers.get("social_distance")))
            add("语速与节奏", _text(modifiers.get("speech_pacing")))
            banned = modifiers.get("banned_action_categories")
            if isinstance(banned, list):
                banned_text = "\n".join(
                    f"- {_text(item)}" for item in banned if _text(item)
                )
                add("禁止的动作类型", banned_text, prefix="\n")

        overrides = action_style.get("style_overrides")
        if isinstance(overrides, dict):
            override_chunks: list[str] = []
            for scene, items in overrides.items():
                items_text = _list_text(items)
                if items_text:
                    override_chunks.append(f"# {scene}\n{items_text}")
            if override_chunks:
                add("场景动作参考", "\n".join(override_chunks), prefix="\n")

    rendered = "\n\n".join(sections).strip()
    if len(rendered) > max_chars:
        rendered = rendered[: max_chars - 1].rstrip() + "…"
    return rendered


def load_persona(persona_id: str, *, max_chars: int = 10000) -> PersonaProfile:
    """load_persona：实现角色人格加载与运行时系统提示渲染对应逻辑。

    Args:
        persona_id: 参数。（str）
        max_chars: 参数。（int）

    Returns:
        PersonaProfile。
    """
    if not _PERSONA_ID_RE.match(persona_id):
        raise ValueError("invalid persona id")
    path = PERSONAS_DIR / f"{persona_id}.json"
    data = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("persona file must contain a JSON object")
    prompt = render_persona_prompt(data, max_chars=max_chars)
    return PersonaProfile(
        persona_id=persona_id,
        code_name=_text(data.get("code_name")),
        full_name=_text(data.get("full_name")),
        prompt=prompt,
    )


def compose_system_prompt(base_prompt: str, persona: PersonaProfile | None) -> str:
    """compose_system_prompt：实现角色人格加载与运行时系统提示渲染对应逻辑。

    Args:
        base_prompt: 参数。（str）
        persona: 参数。（PersonaProfile | None）

    Returns:
        str。
    """
    if persona is None:
        return base_prompt.strip()
    return f"{base_prompt.strip()}\n\n{persona.prompt}"
