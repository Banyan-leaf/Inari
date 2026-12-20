"""工具超时和重试次数决策。"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class RetryPlan:
    timeout_seconds: float
    max_attempts: int
    backoff_seconds: float


def decide_retry(
    *,
    manifest_timeout_seconds: float,
    global_timeout_seconds: float,
    is_mcp: bool,
    risk: str,
) -> RetryPlan:
    return RetryPlan(
        timeout_seconds=min(manifest_timeout_seconds, global_timeout_seconds),
        max_attempts=2 if is_mcp and risk == "read" else 1,
        backoff_seconds=0.2,
    )
