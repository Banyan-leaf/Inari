"""指代改写：用便宜模型把当前消息改写成独立检索查询与关键词。"""

from __future__ import annotations

import logging
import time
from typing import Sequence

from ports.context import RewrittenQuery
from ports.llm import LlmClient, LlmMessage, LlmResponse
from ports.memory import StoredMessage
from shared.json_parse import parse_json_object

logger = logging.getLogger(__name__)


class QueryRewriter:
    def __init__(self, llm: LlmClient, system_prompt: str) -> None:
        self._llm = llm
        self._system_prompt = system_prompt

    async def rewrite(
        self,
        current_text: str,
        history: Sequence[StoredMessage],
    ) -> RewrittenQuery:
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
            for raw in raw_keywords[:12]:
                term = str(raw).strip()
                if term and term not in keywords:
                    keywords.append(term)
        return RewrittenQuery(
            query=query,
            keywords=tuple(keywords),
            usage=response,
            latency_ms=latency_ms,
        )
