#!/usr/bin/env python3
# Inari · 指代改写：用便宜模型把当前消息改写成独立检索查询与关键词
# 文件：system/units/MemoryUnit/query_rewrite.py
# 版本：随 Inari 仓库统一管理
# 依赖：logging, ports.context, ports.llm, ports.memory, shared.json_parse, time, typing
# 联动：被 composition.runtime, tests.integration.test_chat_flow, tests.unit.test_llm_and_extraction, units.ChatUnit.service 导入
# 层级：L2 — 业务单元
"""指代改写：用便宜模型把当前消息改写成独立检索查询与关键词。"""

from __future__ import annotations

import logging
import time
from typing import Sequence, cast

from ports.context import RewrittenQuery
from ports.llm import LlmClient, LlmMessage
from ports.memory import StoredMessage
from shared.json_parse import parse_json_object

logger = logging.getLogger(__name__)


# ============================================================================
# 1. 主要实现
# ============================================================================
class QueryRewriter:
    """QueryRewriter：指代改写：用便宜模型把当前消息改写成独立检索查询与关键词。"""
    def __init__(self, llm: LlmClient, system_prompt: str) -> None:
        """初始化实例。"""
        self._llm = llm
        self._system_prompt = system_prompt

    async def rewrite(
        self,
        current_text: str,
        history: Sequence[StoredMessage],
    ) -> RewrittenQuery:
        """rewrite：实现指代改写：用便宜模型把当前消息改写成独立检索查询与关键词对应逻辑。

        Args:
            current_text: 参数。（str）
            history: 参数。（Sequence[StoredMessage]）

        Returns:
            RewrittenQuery。
        """
        fallback = RewrittenQuery(query=current_text.strip(), keywords=())
        if not current_text.strip():
            return fallback

        lines: list[str] = []
        for message in list(history)[-4:]:
            if message.role not in ("user", "assistant"):
                continue
            lines.append(f"[{message.role}] {message.content}")
        prompt = (
            "<recent_dialogue>\n"
            + "\n".join(lines)
            + "\n</recent_dialogue>\n"
            + "<current_message>\n"
            + current_text
            + "\n</current_message>"
        )
        messages = [
            LlmMessage(role="system", content=self._system_prompt),
            LlmMessage(role="user", content=prompt),
        ]
        started = time.perf_counter()
        try:
            response = await self._llm.chat(
                messages,
                model_role="utility",
                temperature=0.0,
                json_mode=True,
            )
            payload = parse_json_object(response.text)
        except Exception as exc:  # noqa: BLE001 - retrieval must degrade to original text
            logger.warning(
                "query rewrite failed; falling back to original message: %s",
                type(exc).__name__,
            )
            return fallback
        latency_ms = int((time.perf_counter() - started) * 1000)

        query = str(payload.get("query") or "").strip() or fallback.query
        raw_keywords = payload.get("keywords")
        keywords: list[str] = []
        if isinstance(raw_keywords, list):
            for raw in cast(list[object], raw_keywords)[:12]:
                term = str(raw).strip()
                if term and term not in keywords:
                    keywords.append(term)
        return RewrittenQuery(
            query=query,
            keywords=tuple(keywords),
            usage=response,
            latency_ms=latency_ms,
        )
