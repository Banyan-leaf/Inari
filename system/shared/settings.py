"""M0 运行参数：统一从 NoneBot 已加载的配置中读取，不散落硬编码。"""

from __future__ import annotations

from dataclasses import dataclass

from nonebot import get_driver

DEFAULT_M0_REPLY = "Inari 已连通（M0 占位回复，LLM 尚未接入）。"


@dataclass(frozen=True, slots=True)
class M0Settings:
    chat_reply: str
    command_prefixes: tuple[str, ...]
    superusers: frozenset[str] = frozenset()

    @classmethod
    def from_nonebot(cls) -> "M0Settings":
        config = get_driver().config

        reply = getattr(config, "m0_chat_reply", None)
        if not isinstance(reply, str) or not reply.strip():
            reply = DEFAULT_M0_REPLY

        raw_prefixes = getattr(config, "command_start", None)
        prefixes = tuple(
            sorted(
                {
                    str(prefix)
                    for prefix in (raw_prefixes or {"/"})
                    if str(prefix)
                }
            )
        )
        if not prefixes:
            prefixes = ("/",)

        raw_superusers = getattr(config, "superusers", set()) or set()
        superusers = frozenset(str(value) for value in raw_superusers)
        return cls(
            chat_reply=reply,
            command_prefixes=prefixes,
            superusers=superusers,
        )
