#!/usr/bin/env python3
# Inari · DeepSeek Chat Completions 适配器（OpenAI 兼容请求格式）
# 文件：system/adapters/driven/ai/deepseek.py
# 版本：随 Inari 仓库统一管理
# 依赖：httpx, json, ports.llm, shared.llm_settings, typing
# 联动：被 composition.runtime, scripts.backfill_graph, scripts.eval_memory, scripts.rebuild_graph_projection, tests.unit.test_llm_and_extraction 导入
# 层级：Adapter — Driven / ai
"""DeepSeek Chat Completions 适配器（OpenAI 兼容请求格式）。

按当前配置使用 deepseek-flash，开启思考模式；思考强度由
DEEPSEEK_REASONING_EFFORT 控制（当前默认 high）。不传 max_tokens，
回复长度由系统提示词约束。
"""

from __future__ import annotations

from typing import Any, Sequence, cast

import json

import httpx

from ports.llm import (
    LlmError,
    LlmMessage,
    LlmResponse,
    LlmToolCall,
    LlmToolSpec,
    ModelRole,
)
from shared.llm_settings import DeepSeekSettings

JsonObject = dict[str, Any]


def _json_object(value: object) -> JsonObject:
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in cast(dict[object, Any], value).items()}


def _json_list(value: object) -> list[object]:
    return cast(list[object], value) if isinstance(value, list) else []


# ============================================================================
# 1. 主要实现
# ============================================================================
class DeepSeekClient:
    """DeepSeekClient：DeepSeek Chat Completions 适配器（OpenAI 兼容请求格式）。"""
    def __init__(
        self,
        settings: DeepSeekSettings,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        """初始化实例。"""
        self._settings = settings
        timeout = settings.timeout_seconds
        self._client = httpx.AsyncClient(
            base_url=settings.base_url,
            headers={"Authorization": f"Bearer {settings.api_key}"},
            timeout=httpx.Timeout(timeout, connect=min(10.0, timeout)),
            transport=transport,
        )

    async def chat(
        self,
        messages: Sequence[LlmMessage],
        *,
        model_role: ModelRole = "chat",
        temperature: float = 0.7,
        json_mode: bool = False,
        tools: Sequence[LlmToolSpec] | None = None,
        tool_choice: str | None = None,
    ) -> LlmResponse:
        """chat：实现DeepSeek Chat Completions 适配器（OpenAI 兼容请求格式）对应逻辑。

        Args:
            messages: 消息列表。（Sequence[LlmMessage]）
            model_role: 参数。（ModelRole）
            temperature: 参数。（float）
            json_mode: 参数。（bool）
            tools: 工具列表。（Sequence[LlmToolSpec] | None）
            tool_choice: 参数。（str | None）

        Returns:
            LlmResponse。
        """
        model = (
            self._settings.chat_model
            if model_role == "chat"
            else self._settings.utility_model
        )
        payload_messages: list[dict[str, object]] = []
        for message in messages:
            item: dict[str, object] = {
                "role": message.role,
                "content": message.content,
            }
            if message.tool_calls:
                item["tool_calls"] = [
                    {
                        "id": call.id,
                        "type": "function",
                        "function": {
                            "name": call.name,
                            "arguments": call.arguments,
                        },
                    }
                    for call in message.tool_calls
                ]
            if message.tool_call_id:
                item["tool_call_id"] = message.tool_call_id
            payload_messages.append(item)

        payload: dict[str, object] = {
            "model": model,
            "messages": payload_messages,
            "temperature": temperature,
            "stream": False,
            # 允许思考，思考强度由 DeepSeekSettings.reasoning_effort 控制。
            "thinking": {"type": "enabled"},
            "reasoning_effort": self._settings.reasoning_effort,
        }
        if json_mode:
            payload["response_format"] = {"type": "json_object"}
        if tools:
            payload["tools"] = [
                {
                    "type": "function",
                    "function": {
                        "name": tool.name,
                        "description": tool.description,
                        "parameters": tool.parameters,
                    },
                }
                for tool in tools
            ]
            payload["tool_choice"] = tool_choice or "auto"

        try:
            response = await self._client.post("/chat/completions", json=payload)
            response.raise_for_status()
        except httpx.TimeoutException as exc:
            raise LlmError("DeepSeek request timed out") from exc
        except httpx.HTTPStatusError as exc:
            raise LlmError(f"DeepSeek HTTP {exc.response.status_code}") from exc
        except httpx.HTTPError as exc:
            raise LlmError(f"DeepSeek transport error: {type(exc).__name__}") from exc

        try:
            data = _json_object(response.json())
        except ValueError as exc:
            raise LlmError("DeepSeek returned invalid JSON") from exc

        choices = _json_list(data.get("choices"))
        choice = _json_object(choices[0]) if choices else {}
        message = _json_object(choice.get("message"))
        usage = _json_object(data.get("usage"))
        details = _json_object(usage.get("completion_tokens_details"))
        reasoning = message.get("reasoning_content")
        raw_tool_calls = _json_list(message.get("tool_calls"))
        tool_calls: list[LlmToolCall] = []
        for index, raw_value in enumerate(raw_tool_calls):
            raw = _json_object(raw_value)
            function = _json_object(raw.get("function"))
            name = str(function.get("name") or "").strip()
            if not name:
                continue
            raw_arguments = function.get("arguments")
            if isinstance(raw_arguments, str):
                arguments = raw_arguments
            elif raw_arguments is None:
                arguments = "{}"
            else:
                arguments = json.dumps(raw_arguments, ensure_ascii=False)
            tool_calls.append(
                LlmToolCall(
                    id=str(raw.get("id") or f"call_{index}"),
                    name=name,
                    arguments=arguments,
                )
            )
        return LlmResponse(
            text=str(message.get("content") or ""),
            model=str(data.get("model") or model),
            prompt_tokens=int(usage.get("prompt_tokens") or 0),
            completion_tokens=int(usage.get("completion_tokens") or 0),
            total_tokens=int(usage.get("total_tokens") or 0),
            finish_reason=choice.get("finish_reason"),
            reasoning_content=reasoning if isinstance(reasoning, str) and reasoning else None,
            reasoning_tokens=int(details.get("reasoning_tokens") or 0),
            tool_calls=tuple(tool_calls),
        )

    async def aclose(self) -> None:
        """aclose：实现DeepSeek Chat Completions 适配器（OpenAI 兼容请求格式）对应逻辑。

        Returns:
            None。
        """
        await self._client.aclose()

    def __repr__(self) -> str:
        """返回调试字符串表示。"""
        return (
            f"DeepSeekClient(model={self._settings.chat_model!r}, "
            f"utility={self._settings.utility_model!r})"
        )
