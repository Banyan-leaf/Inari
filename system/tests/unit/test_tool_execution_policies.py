#!/usr/bin/env python3
"""工具执行纯策略测试矩阵。"""

from __future__ import annotations

import unittest

from core.tool_execution import (
    AccessInput,
    circuit_is_open,
    decide_access,
    decide_approval,
    decide_retry,
    evaluate_rate_limit,
    idempotency_key,
    update_circuit,
)


class ToolExecutionPolicyTest(unittest.TestCase):
    def _access(self, **overrides: object):
        values: dict[str, object] = {
            "enabled": True,
            "scope_type": "private",
            "allowed_scopes": ("group", "private"),
            "admin_only": False,
            "is_admin": True,
            "risk": "read",
            "allowlisted": True,
            "policy_decision": None,
        }
        values.update(overrides)
        return decide_access(AccessInput(**values))  # type: ignore[arg-type]

    def test_access_denial_priority_and_dangerous_boundary(self) -> None:
        self.assertEqual(self._access(enabled=False).error_type, "ToolDenied")
        self.assertEqual(
            self._access(policy_decision="deny").error_type,
            "ToolPolicyDenied",
        )
        self.assertEqual(
            self._access(risk="write", is_admin=False).error_type,
            "ToolWriteAdminOnly",
        )
        self.assertEqual(
            self._access(risk="dangerous", scope_type="group").error_type,
            "ToolDangerousAdminPrivateOnly",
        )
        self.assertTrue(self._access(risk="dangerous").allowed)

    def test_approval_plan_uses_short_dangerous_expiry(self) -> None:
        read = decide_approval(
            risk="read",
            manifest_requires_approval=False,
            policy_requires_approval=None,
            approval_timeout_seconds=300,
            dangerous_timeout_seconds=60,
        )
        self.assertFalse(read.required)
        dangerous = decide_approval(
            risk="dangerous",
            manifest_requires_approval=True,
            policy_requires_approval=None,
            approval_timeout_seconds=300,
            dangerous_timeout_seconds=60,
        )
        self.assertTrue(dangerous.required)
        self.assertTrue(dangerous.confirmation_code_required)
        self.assertEqual(dangerous.timeout_seconds, 60)

    def test_rate_limit_prunes_window_before_deciding(self) -> None:
        allowed = evaluate_rate_limit((1.0, 50.0), now=70.0, limit=2)
        self.assertTrue(allowed.allowed)
        self.assertEqual(allowed.timestamps, (50.0, 70.0))
        blocked = evaluate_rate_limit((50.0, 60.0), now=70.0, limit=2)
        self.assertFalse(blocked.allowed)
        self.assertEqual(blocked.timestamps, (50.0, 60.0))

    def test_retry_circuit_and_idempotency_decisions(self) -> None:
        retry = decide_retry(
            manifest_timeout_seconds=30.0,
            global_timeout_seconds=20.0,
            is_mcp=True,
            risk="read",
        )
        self.assertEqual((retry.timeout_seconds, retry.max_attempts), (20.0, 2))
        first = update_circuit(failure_count=0, succeeded=False, now=100.0)
        second = update_circuit(
            failure_count=first.failure_count,
            succeeded=False,
            now=101.0,
        )
        opened = update_circuit(
            failure_count=second.failure_count,
            succeeded=False,
            now=102.0,
        )
        self.assertEqual(opened.failure_count, 0)
        self.assertTrue(circuit_is_open(open_until=opened.open_until or 0, now=120.0))
        self.assertEqual(
            idempotency_key("request-1", "tool", "hash"),
            ("request-1", "tool", "hash"),
        )


if __name__ == "__main__":
    unittest.main()
