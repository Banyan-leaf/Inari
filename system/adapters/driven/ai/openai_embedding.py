"""OpenAI 兼容 /embeddings 适配器（SiliconFlow、OpenAI 等均适用）。"""

from __future__ import annotations

import math

import httpx

from ports.embedding import EmbeddingError
from shared.embedding_settings import EmbeddingSettings


class OpenAIEmbeddingProvider:
    def __init__(
        self,
        settings: EmbeddingSettings,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._settings = settings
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
        return self._dimension

    async def embed(self, texts: list[str]) -> list[list[float]]:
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
            payload = response.json()
        except ValueError as exc:
            raise EmbeddingError("embedding endpoint returned invalid JSON") from exc

        items = payload.get("data") if isinstance(payload, dict) else None
        if not isinstance(items, list) or len(items) != len(texts):
            raise EmbeddingError("embedding count mismatch")

        try:
            ordered = sorted(items, key=lambda item: int(item.get("index", 0)))
        except (AttributeError, TypeError, ValueError) as exc:
            raise EmbeddingError("invalid embedding response items") from exc

        vectors: list[list[float]] = []
        for item in ordered:
            raw = item.get("embedding") if isinstance(item, dict) else None
            if not isinstance(raw, list) or not raw:
                raise EmbeddingError("missing embedding vector")
            try:
                vector = [float(value) for value in raw]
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
        await self._client.aclose()

    def __repr__(self) -> str:
        return (
            f"OpenAIEmbeddingProvider(model={self.model!r}, "
            f"dimension={self._dimension})"
        )
