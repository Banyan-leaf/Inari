"""Embedding 端口：M1 接入在线模型时实现。"""

from __future__ import annotations

from typing import Protocol


class EmbeddingError(RuntimeError):
    """在线 Embedding 调用失败；消息中不包含密钥或完整请求体。"""


class EmbeddingProvider(Protocol):
    model: str

    @property
    def dimension(self) -> int: ...

    async def embed(self, texts: list[str]) -> list[list[float]]: ...
