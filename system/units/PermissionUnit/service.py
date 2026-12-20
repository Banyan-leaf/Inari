#!/usr/bin/env python3
# Inari · scope 级工具策略解析（global/group/private/user，deny 优先）
# 文件：system/units/PermissionUnit/service.py
# 版本：随 Inari 仓库统一管理
# 依赖：typing
# 联动：被 units.ToolUnit.manager 导入
# 层级：L2 — 业务单元
"""scope 级工具策略解析（global/group/private/user，deny 优先）。"""

from __future__ import annotations

from typing import Any

from ports.memory import MemoryScope


# ============================================================================
# 1. 主要实现
# ============================================================================
class PermissionService:
    """PermissionService：scope 级工具策略解析（global/group/private/user，deny 优先）。"""
    def __init__(self) -> None:
        """初始化实例。"""
        self._policies: dict[tuple[str, str, str], dict[str, Any]] = {}

    def set_policies(self, policies: list[dict[str, Any]]) -> None:
        """set_policies：实现scope 级工具策略解析（global/group/private/user，deny 优先）对应逻辑。

        Args:
            policies: 参数。（list[dict]）

        Returns:
            None。
        """
        normalized: dict[tuple[str, str, str], dict[str, Any]] = {}
        for policy in policies:
            key = (
                str(policy["scope_type"]),
                str(policy["scope_id"]),
                str(policy["tool_name"]),
            )
            normalized[key] = {
                "decision": policy.get("decision"),
                "require_approval": policy.get("require_approval"),
                "rate_limit_per_minute": policy.get("rate_limit_per_minute"),
            }
        self._policies = normalized

    def policy_for(
        self, scope: MemoryScope, user_id: str | None, tool_name: str
    ) -> dict[str, Any]:
        """policy_for：实现scope 级工具策略解析（global/group/private/user，deny 优先）对应逻辑。

        Args:
            scope: 记忆作用域。
            user_id: QQ 用户 ID。（str | None）
            tool_name: 工具名称。（str）

        Returns:
            dict。
        """
        keys = [
            ("global", "*", tool_name),
            (scope.type, scope.id, tool_name),
        ]
        if user_id:
            keys.append(("user", str(user_id), tool_name))
        matches = [self._policies[key] for key in keys if key in self._policies]
        decisions = {item.get("decision") for item in matches}
        approvals = [item.get("require_approval") for item in matches]
        limits: list[int] = []
        for item in matches:
            raw_limit = item.get("rate_limit_per_minute")
            if raw_limit is not None:
                limits.append(int(raw_limit))
        positive_limits = [value for value in limits if value > 0]
        if positive_limits:
            rate_limit = min(positive_limits)
        elif limits:
            rate_limit = 0
        else:
            rate_limit = None
        return {
            "decision": "deny"
            if "deny" in decisions
            else ("allow" if "allow" in decisions else None),
            "require_approval": True
            if any(value is True for value in approvals)
            else (False if approvals else None),
            "rate_limit_per_minute": rate_limit,
        }
