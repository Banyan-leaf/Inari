"""工具调用幂等键生成。"""

from __future__ import annotations


def idempotency_key(
    request_id: str, tool_name: str, arguments_hash: str
) -> tuple[str, str, str]:
    return request_id, tool_name, arguments_hash
