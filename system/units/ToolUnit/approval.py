#!/usr/bin/env python3
"""工具调用审批用例服务。"""

from __future__ import annotations

from dataclasses import dataclass
import secrets
from uuid import UUID

from core.tool_execution import decide_approval
from ports.tools import ToolContext, ToolManifest, ToolResult, ToolStore
from shared.tool_settings import ToolSettings


@dataclass(frozen=True, slots=True)
class ApprovalOutcome:
    approval_id: UUID | None = None
    result: ToolResult | None = None


class ApprovalService:
    """查找、消费或创建一次工具审批。"""

    def __init__(self, store: ToolStore | None, settings: ToolSettings) -> None:
        self._store = store
        self._settings = settings

    async def authorize(
        self,
        *,
        tool_name: str,
        manifest: ToolManifest,
        policy_requires_approval: bool | None,
        context: ToolContext,
        arguments_hash: str,
        arguments_preview: str,
    ) -> ApprovalOutcome:
        plan = decide_approval(
            risk=manifest.risk,
            manifest_requires_approval=manifest.requires_approval,
            policy_requires_approval=policy_requires_approval,
            approval_timeout_seconds=self._settings.approval_timeout_seconds,
            dangerous_timeout_seconds=(
                self._settings.dangerous_approval_timeout_seconds
            ),
        )
        if not plan.required:
            return ApprovalOutcome()
        if self._store is None:
            return ApprovalOutcome(
                result=ToolResult(
                    False,
                    "该工具需要审批，但审批服务当前未就绪。",
                    "ApprovalStoreUnavailable",
                )
            )

        approved = await self._store.find_approved(
            scope=context.scope,
            user_id=context.user_id,
            tool_name=tool_name,
            arguments_hash=arguments_hash,
        )
        if approved is not None and await self._store.consume_approval(approved.id):
            return ApprovalOutcome(approval_id=approved.id)

        confirmation_code = (
            f"{secrets.randbelow(900000) + 100000}"
            if plan.confirmation_code_required
            else None
        )
        approval = await self._store.create_pending(
            request_id=context.request_id,
            scope=context.scope,
            user_id=context.user_id,
            tool_name=tool_name,
            arguments_hash=arguments_hash,
            arguments_preview=arguments_preview,
            timeout_seconds=plan.timeout_seconds,
            request_text=context.request_text,
            request_is_admin=context.is_admin,
            confirmation_code=confirmation_code,
        )
        code_hint = f"确认码：{confirmation_code}；" if confirmation_code else ""
        return ApprovalOutcome(
            approval_id=approval.id,
            result=ToolResult(
                False,
                f"该工具需要管理员审批。审批编号：{approval.id}；{code_hint}"
                f"请管理员在有效期内发送 /approve {approval.id}"
                f"{' ' + confirmation_code if confirmation_code else ''} 或 "
                f"/deny {approval.id}，批准后请重新发起相同请求。",
                "ApprovalRequired",
                approval.id,
            ),
        )
