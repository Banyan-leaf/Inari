"""命令前缀与参数解析；不依赖具体聊天协议。"""

from __future__ import annotations

FORGET_PHRASES = frozenset({"忘掉我", "忘记我"})
CHECKED_COMMANDS = frozenset(
    {"ping", "help", "memory", "forget", "forget-all", "approve", "approvals", "deny"}
)


def parse_command(
    text: str, prefixes: tuple[str, ...]
) -> tuple[str, tuple[str, ...]] | None:
    """返回 (command, args)；无命令前缀时返回 None。

    带前缀但没有命令名时返回 ("", ())，由 router 归入 ignore。
    """

    stripped = text.strip()
    matched = next(
        (prefix for prefix in sorted(prefixes, key=len, reverse=True) if stripped.startswith(prefix)),
        None,
    )
    if matched is None:
        return None
    remainder = stripped[len(matched):].lstrip()
    if not remainder:
        return "", ()
    parts = remainder.split()
    return parts[0].lower(), tuple(parts[1:])
