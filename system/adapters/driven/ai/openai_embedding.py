#!/usr/bin/env python3
# Inari · OpenAI 兼容 /embeddings 适配器（SiliconFlow、OpenAI 等均适用）
# 文件：system/adapters/driven/ai/openai_embedding.py
# 版本：随 Inari 仓库统一管理
# 依赖：httpx, math, ports.embedding, shared.embedding_settings
# 联动：被 composition.runtime, scripts.eval_memory, scripts.reindex_embeddings, tests.unit.test_embedding_client 导入
# 层级：Adapter — Driven / ai
"""OpenAI 兼容 /embeddings 适配器（SiliconFlow、OpenAI 等均适用）。"""

from __future__ import annotations

import math
from typing import Any, cast

import httpx

from ports.embedding import EmbeddingError
from shared.embedding_settings import EmbeddingSettings

JsonObject = dict[str, Any]


def _json_object(value: object) -> JsonObject:
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in cast(dict[object, Any], value).items()}


# ============================================================================
# 1. 主要实现
# ============================================================================
class OpenAIEmbeddingProvider:
    """OpenAIEmbeddingProvider：OpenAI 兼容 /embeddings 适配器（SiliconFlow、OpenAI 等均适用）。"""
    def __init__(
        self,
        settings: EmbeddingSettings,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        """初始化实例。"""
        self.model = settings.model
        self._dimension = settings.dimension
        timeout = settings.timeout_seconds
        self._client = httpx.AsyncClient(
            base_url=settings.base_url,
            headers={"Authorization": f"Bearer {settings.api_key}"},
            timeout=httpx.Timeout(timeout, connect=min(10.0, timeout)),
            transport=transport,
        )

    @property
    def dimension(self) -> int:
        """dimension：实现OpenAI 兼容 /embeddings 适配器（SiliconFlow、OpenAI 等均适用）对应逻辑。

        Returns:
            int。
        """
        return self._dimension

    async def embed(self, texts: list[str]) -> list[list[float]]:
        """embed：实现OpenAI 兼容 /embeddings 适配器（SiliconFlow、OpenAI 等均适用）对应逻辑。

        Args:
            texts: 参数。（list[str]）

        Returns:
            list[list[float]]。
        """
        if not texts:
            return []
        try:
            response = await self._client.post(
                "/embeddings",
                json={"model": self.model, "input": list(texts)},
            )
            response.raise_for_status()
        except httpx.TimeoutException as exc:
            raise EmbeddingError("embedding request timed out") from exc
        except httpx.HTTPStatusError as exc:
            raise EmbeddingError(
                f"embedding HTTP {exc.response.status_code}"
            ) from exc
        except httpx.HTTPError as exc:
            raise EmbeddingError(
                f"embedding transport error: {type(exc).__name__}"
            ) from exc

        try:
            payload = _json_object(response.json())
        except ValueError as exc:
            raise EmbeddingError("embedding endpoint returned invalid JSON") from exc

        raw_items = payload.get("data")
        items = cast(list[object], raw_items) if isinstance(raw_items, list) else None
        if not isinstance(items, list) or len(items) != len(texts):
            raise EmbeddingError("embedding count mismatch")

        try:
            ordered = sorted(
                (_json_object(item) for item in items),
                key=lambda item: int(item.get("index", 0)),
            )
        except (AttributeError, TypeError, ValueError) as exc:
            raise EmbeddingError("invalid embedding response items") from exc

        vectors: list[list[float]] = []
        for item in ordered:
            raw = item.get("embedding")
            if not isinstance(raw, list) or not raw:
                raise EmbeddingError("missing embedding vector")
            try:
                vector = [float(cast(Any, value)) for value in cast(list[object], raw)]
            except (TypeError, ValueError) as exc:
                raise EmbeddingError("invalid embedding vector") from exc
            if any(not math.isfinite(value) for value in vector):
                raise EmbeddingError("non-finite embedding value")
            if len(vector) != self._dimension:
                raise EmbeddingError(
                    f"embedding dimension mismatch: got {len(vector)}, expected {self._dimension}"
                )
            vectors.append(vector)
        return vectors

    async def aclose(self) -> None:
        """aclose：实现OpenAI 兼容 /embeddings 适配器（SiliconFlow、OpenAI 等均适用）对应逻辑。

        Returns:
            None。
        """
        await self._client.aclose()

    def __repr__(self) -> str:
        """返回调试字符串表示。"""
        return (
            f"OpenAIEmbeddingProvider(model={self.model!r}, "
            f"dimension={self._dimension})"
        )
