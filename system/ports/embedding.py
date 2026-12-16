#!/usr/bin/env python3
# Inari · Embedding 端口：M1 接入在线模型时实现
# 文件：system/ports/embedding.py
# 版本：随 Inari 仓库统一管理
# 依赖：typing
# 联动：被 adapters.driven.ai.openai_embedding, core.context.pipeline, tests.unit.test_embedding_client, units.ChatUnit.service 导入
# 层级：L0 — Ports
"""Embedding 端口：M1 接入在线模型时实现。"""

from __future__ import annotations

from typing import Protocol


# ============================================================================
# 1. 主要实现
# ============================================================================
class EmbeddingError(RuntimeError):
    """在线 Embedding 调用失败；消息中不包含密钥或完整请求体。"""


class EmbeddingProvider(Protocol):
    """EmbeddingProvider：Embedding 端口：M1 接入在线模型时实现的端口/协议接口。"""
    model: str

    @property
    def dimension(self) -> int: ...

    async def embed(self, texts: list[str]) -> list[list[float]]: ...
