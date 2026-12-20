"""工具审批需求与有效期决策。"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class ApprovalPlan:
    required: bool
    timeout_seconds: int
    confirmation_code_required: bool


def decide_approval(
    *,
    risk: str,
    manifest_requires_approval: bool,
    policy_requires_approval: bool | None,
    approval_timeout_seconds: int,
    dangerous_timeout_seconds: int,
) -> ApprovalPlan:
    dangerous = risk == "dangerous"
    return ApprovalPlan(
        required=(
            manifest_requires_approval
            or risk != "read"
            or policy_requires_approval is True
        ),
        timeout_seconds=(
            dangerous_timeout_seconds if dangerous else approval_timeout_seconds
        ),
        confirmation_code_required=dangerous,
    )
