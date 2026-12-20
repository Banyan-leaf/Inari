#!/usr/bin/env python3
# Inari · 对话回复后处理：风格清理、重写与审批提示
# 文件：system/units/ChatUnit/reply_post_processor.py
# 版本：随 Inari 仓库统一管理
# 依赖：core.dialog.style_guard, ports.llm, ports.memory, shared.chat_settings, shared.observability, units.LlmUnit.service
# 联动：被 composition.runtime, units.ChatUnit.service 导入
# 层级：L2 — 业务单元
"""对话回复后处理：风格清理、重写与审批提示。"""

from __future__ import annotations

from collections.abc import Sequence

from core.dialog.style_guard import StyleGuard
from ports.memory import MemoryScope
from shared.chat_settings import ChatRuntimeSettings
from shared.observability import emit_event
from units.LlmUnit.service import LlmService


class ReplyPostProcessor:
    """在回复持久化前执行风格约束，并附加待审批工具提示。"""

    def __init__(
        self,
        *,
        llm_unit: LlmService,
        chat_settings: ChatRuntimeSettings,
        style_guard: StyleGuard | None = None,
    ) -> None:
        self._llm_unit = llm_unit
        self._chat_settings = chat_settings
        self._style_guard = style_guard or StyleGuard()

    async def process(
        self,
        *,
        text: str,
        approval_ids: Sequence[str],
        request_id: str,
        scope: MemoryScope,
    ) -> str:
        """返回经过风格约束并带有审批提示的最终文本。"""

        original_text = text.strip()
        reply_text = original_text
        if self._chat_settings.style_guard_enabled:
            guard = self._style_guard.clean(reply_text)
            initial_flags = list(guard.flags)
            reply_text = guard.text
            if self._chat_settings.style_rewrite_enabled and guard.needs_rewrite:
                rewrite_response, rewrite_latency, rewrite_error = (
                    await self._llm_unit.rewrite_style(reply_text)
                )
                if rewrite_response is not None and rewrite_response.text.strip():
                    await self._llm_unit.log_usage(
                        request_id,
                        scope,
                        "style_rewrite",
                        rewrite_response,
                        rewrite_latency,
                    )
                    final_guard = self._style_guard.clean(
                        rewrite_response.text.strip()
                    )
                    reply_text = final_guard.text
                else:
                    await self._llm_unit.log_usage(
                        request_id,
                        scope,
                        "style_rewrite",
                        None,
                        rewrite_latency,
                        success=False,
                        error_type=rewrite_error or "EmptyStyleRewrite",
                    )
            emit_event(
                "style.guard",
                request_id=request_id,
                scope=str(scope),
                flags=initial_flags,
                remaining_flags=list(self._style_guard.clean(reply_text).flags),
                changed=reply_text != original_text,
            )

        if approval_ids:
            unique_approvals = list(dict.fromkeys(approval_ids))
            hints = "；".join(
                f"/approve {approval_id} 或 /deny {approval_id}"
                for approval_id in unique_approvals[:3]
            )
            reply_text = f"{reply_text}\n\n工具调用待管理员审批：{hints}"
        return reply_text
