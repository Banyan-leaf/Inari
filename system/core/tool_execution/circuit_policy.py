"""MCP 熔断器的纯状态转换。"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True, slots=True)
class CircuitUpdate:
    failure_count: int
    open_until: float | None


def circuit_is_open(*, open_until: float, now: float) -> bool:
    return open_until > now


def update_circuit(
    *,
    failure_count: int,
    succeeded: bool,
    now: float,
    failure_threshold: int = 3,
    cooldown_seconds: float = 60.0,
) -> CircuitUpdate:
    if succeeded:
        return CircuitUpdate(0, None)
    next_count = failure_count + 1
    if next_count >= failure_threshold:
        return CircuitUpdate(0, now + cooldown_seconds)
    return CircuitUpdate(next_count, None)
