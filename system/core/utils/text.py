"""协议无关的纯文本回复切段。"""

from __future__ import annotations

MAX_PLAIN_TEXT_CHARS = 1000


def split_reply_text(text: str, limit: int = MAX_PLAIN_TEXT_CHARS) -> list[str]:
    """把长回复切成 QQ 友好的短段落，优先在换行处切分。"""

    remaining = text.strip()
    if not remaining:
        return []
    chunks: list[str] = []
    while len(remaining) > limit:
        cut = remaining.rfind("\n", 0, limit + 1)
        if cut < limit // 2:
            cut = limit
        chunk = remaining[:cut].strip()
        if chunk:
            chunks.append(chunk)
        remaining = remaining[cut:].strip()
    if remaining:
        chunks.append(remaining)
    return chunks
