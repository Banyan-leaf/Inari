#!/usr/bin/env python3
# Inari · M0 运行参数：统一从环境变量读取，不依赖具体机器人框架
# 文件：system/shared/settings.py
# 版本：随 Inari 仓库统一管理
# 依赖：dataclasses, json, os
# 联动：被 adapters.driving.message_dispatcher, composition.bootstrap 导入
# 层级：Shared — 配置与公共设施
"""M0 运行参数：统一从环境变量读取，不依赖具体机器人框架。"""

from __future__ import annotations

from dataclasses import dataclass
import json
import os

DEFAULT_M0_REPLY = "Inari 已连通（M0 占位回复，LLM 尚未接入）。"


def _env_list(name: str, default: tuple[str, ...]) -> tuple[str, ...]:
    """解析 JSON 数组或逗号分隔列表形式的环境变量。"""

    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    value = raw.strip()
    try:
        parsed = json.loads(value)
    except ValueError:
        parsed = [part.strip() for part in value.split(",") if part.strip()]
    if isinstance(parsed, str):
        parsed = [parsed]
    if not isinstance(parsed, (list, tuple, set)):
        return default
    items = {str(item).strip() for item in parsed if str(item).strip()}
    return tuple(sorted(items)) if items else default


@dataclass(frozen=True, slots=True)
class M0Settings:
    """M0Settings：M0 运行参数：统一从环境变量读取，不依赖具体机器人框架。"""

    chat_reply: str
    command_prefixes: tuple[str, ...]
    superusers: frozenset[str] = frozenset()

    @classmethod
    def from_env(cls) -> "M0Settings":
        """从进程环境变量构造运行参数。"""

        reply = os.getenv("M0_CHAT_REPLY", "").strip() or DEFAULT_M0_REPLY
        prefixes = _env_list("COMMAND_START", ("/",))
        superusers = frozenset(_env_list("SUPERUSERS", ()))
        return cls(
            chat_reply=reply,
            command_prefixes=prefixes,
            superusers=superusers,
        )
