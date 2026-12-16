#!/usr/bin/env python3
# Inari · test_embedding_client
# 文件：system/tests/unit/test_embedding_client.py
# 版本：随 Inari 仓库统一管理
# 依赖：adapters.driven.ai.openai_embedding, httpx, json, ports.embedding, shared.embedding_settings, unittest
# 联动：无直接导入方
# 层级：Test — 单元/集成测试

"""测试模块：system/tests/unit/test_embedding_client.py。"""
from __future__ import annotations

import json
import unittest

import httpx

from adapters.driven.ai.openai_embedding import OpenAIEmbeddingProvider
from ports.embedding import EmbeddingError
from shared.embedding_settings import EmbeddingSettings


# ============================================================================
# 1. 主要实现
# ============================================================================
class OpenAIEmbeddingProviderTest(unittest.IsolatedAsyncioTestCase):
    """OpenAIEmbeddingProviderTest：测试用例集合。"""
    async def test_posts_embeddings_and_orders_by_index(self) -> None:
        """测试用例：test_posts_embeddings_and_orders_by_index。"""
        seen = {}

        def handler(request: httpx.Request) -> httpx.Response:
            seen["path"] = request.url.path
            seen["auth"] = request.headers.get("authorization")
            seen["payload"] = json.loads(request.content)
            return httpx.Response(
                200,
                json={
                    "data": [
                        {"index": 1, "embedding": [0.0, 1.0, 0.0]},
                        {"index": 0, "embedding": [1.0, 0.0, 0.0]},
                    ]
                },
            )

        settings = EmbeddingSettings(
            base_url="https://embed.example.test/v1",
            api_key="embed-key",
            model="BAAI/bge-m3",
            dimension=3,
        )
        provider = OpenAIEmbeddingProvider(
            settings, transport=httpx.MockTransport(handler)
        )
        try:
            vectors = await provider.embed(["咖啡", "上海"])
        finally:
            await provider.aclose()

        self.assertEqual(seen["path"], "/v1/embeddings")
        self.assertEqual(seen["auth"], "Bearer embed-key")
        self.assertEqual(seen["payload"]["model"], "BAAI/bge-m3")
        self.assertEqual(seen["payload"]["input"], ["咖啡", "上海"])
        self.assertEqual(vectors, [[1.0, 0.0, 0.0], [0.0, 1.0, 0.0]])

    async def test_dimension_mismatch_and_http_error(self) -> None:
        """测试用例：test_dimension_mismatch_and_http_error。"""
        def mismatch(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200, json={"data": [{"index": 0, "embedding": [1.0, 0.0]}]}
            )

        settings = EmbeddingSettings(
            base_url="https://embed.example.test",
            api_key="embed-secret",
            model="m",
            dimension=3,
        )
        provider = OpenAIEmbeddingProvider(
            settings, transport=httpx.MockTransport(mismatch)
        )
        try:
            with self.assertRaises(EmbeddingError):
                await provider.embed(["x"])
        finally:
            await provider.aclose()

        def failure(request: httpx.Request) -> httpx.Response:
            return httpx.Response(401, json={"error": "unauthorized"})

        provider = OpenAIEmbeddingProvider(
            settings, transport=httpx.MockTransport(failure)
        )
        try:
            with self.assertRaises(EmbeddingError) as ctx:
                await provider.embed(["x"])
            self.assertIn("401", str(ctx.exception))
            self.assertNotIn("embed-secret", str(ctx.exception))
        finally:
            await provider.aclose()

    async def test_empty_input_skips_http(self) -> None:
        """测试用例：test_empty_input_skips_http。"""
        called = False

        def handler(request: httpx.Request) -> httpx.Response:
            nonlocal called
            called = True
            return httpx.Response(500)

        settings = EmbeddingSettings(
            base_url="https://embed.example.test",
            api_key="k",
            model="m",
            dimension=3,
        )
        provider = OpenAIEmbeddingProvider(
            settings, transport=httpx.MockTransport(handler)
        )
        try:
            self.assertEqual(await provider.embed([]), [])
            self.assertFalse(called)
        finally:
            await provider.aclose()


if __name__ == "__main__":
    unittest.main()
