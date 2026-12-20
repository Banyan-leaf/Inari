"""滑动窗口限流的纯状态转换。"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class RateLimitDecision:
    allowed: bool
    timestamps: tuple[float, ...]


def evaluate_rate_limit(
    timestamps: tuple[float, ...],
    *,
    now: float,
    limit: int,
    window_seconds: float = 60.0,
) -> RateLimitDecision:
    retained = tuple(
        timestamp
        for timestamp in timestamps
        if now - timestamp < window_seconds
    )
    if limit <= 0:
        return RateLimitDecision(True, retained)
    if len(retained) >= limit:
        return RateLimitDecision(False, retained)
    return RateLimitDecision(True, (*retained, now))
