"""工具访问决策；不读取数据库，不执行工具。"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class AccessInput:
    enabled: bool
    scope_type: str
    allowed_scopes: tuple[str, ...]
    admin_only: bool
    is_admin: bool
    risk: str
    allowlisted: bool
    policy_decision: str | None


@dataclass(frozen=True, slots=True)
class AccessDecision:
    allowed: bool
    error_type: str | None = None
    message: str = ""


def decide_access(value: AccessInput) -> AccessDecision:
    """按既有优先级返回访问结果。"""

    if (
        not value.enabled
        or value.scope_type not in value.allowed_scopes
        or (value.admin_only and not value.is_admin)
        or not value.allowlisted
    ):
        return AccessDecision(
            False,
            "ToolDenied",
            "当前会话没有该工具的使用权限。",
        )
    if value.policy_decision == "deny":
        return AccessDecision(
            False,
            "ToolPolicyDenied",
            "当前会话的策略拒绝该工具。",
        )
    if value.risk != "read" and not value.is_admin:
        return AccessDecision(
            False,
            "ToolWriteAdminOnly",
            "写类工具仅管理员可用。",
        )
    if value.risk == "dangerous" and value.scope_type != "private":
        return AccessDecision(
            False,
            "ToolDangerousAdminPrivateOnly",
            "危险工具仅在管理员私聊中可用。",
        )
    return AccessDecision(True)
