#!/usr/bin/env python3
"""工具执行协调器与 MCP 韧性状态。"""

from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

from core.tool_execution import RetryPlan, circuit_is_open, update_circuit
from ports.tools import Tool, ToolContext, ToolResult

logger = logging.getLogger(__name__)


class McpResilienceState:
    """持有 MCP 熔断器运行时状态，决策委托给纯策略。"""

    def __init__(self) -> None:
        self._failures: dict[str, int] = {}
        self._circuit_until: dict[str, float] = {}

    def is_open(self, server_name: str, *, now: float | None = None) -> bool:
        return circuit_is_open(
            open_until=self._circuit_until.get(server_name, 0.0),
            now=time.monotonic() if now is None else now,
        )

    def record(
        self, server_name: str, *, succeeded: bool, now: float | None = None
    ) -> None:
        update = update_circuit(
            failure_count=self._failures.get(server_name, 0),
            succeeded=succeeded,
            now=time.monotonic() if now is None else now,
        )
        if update.failure_count:
            self._failures[server_name] = update.failure_count
        else:
            self._failures.pop(server_name, None)
        if update.open_until is None:
            self._circuit_until.pop(server_name, None)
        else:
            self._circuit_until[server_name] = update.open_until

    def unhealthy_servers(self, *, now: float | None = None) -> set[str]:
        current = time.monotonic() if now is None else now
        return {
            name
            for name, until in self._circuit_until.items()
            if circuit_is_open(open_until=until, now=current)
        }

    def reset(self) -> None:
        self._failures.clear()
        self._circuit_until.clear()


class ToolExecutionCoordinator:
    """执行一个已经通过访问、参数和审批检查的工具调用。"""

    def __init__(self, resilience: McpResilienceState) -> None:
        self._resilience = resilience

    async def execute(
        self,
        *,
        tool_name: str,
        tool: Tool,
        arguments: dict[str, Any],
        context: ToolContext,
        server_name: str | None,
        retry: RetryPlan,
    ) -> ToolResult:
        result: ToolResult | None = None
        last_error = "ToolError"
        last_attempt_timed_out = False
        for attempt in range(retry.max_attempts):
            last_attempt_timed_out = False
            try:
                result = await asyncio.wait_for(
                    tool.execute(arguments, context),
                    timeout=retry.timeout_seconds,
                )
            except asyncio.TimeoutError:
                last_attempt_timed_out = True
                result = None
                last_error = "ToolTimeout"
            except asyncio.CancelledError:
                raise
            except Exception as exc:  # noqa: BLE001 - 转为模型可见错误
                logger.warning("tool %s failed: %s", tool_name, type(exc).__name__)
                last_error = type(exc).__name__
                result = ToolResult(False, "工具执行失败。", last_error)
            if result is not None and result.ok:
                break
            if attempt + 1 < retry.max_attempts:
                await asyncio.sleep(retry.backoff_seconds)

        if result is None:
            if last_attempt_timed_out:
                result = ToolResult(
                    False,
                    f"工具 {tool_name} 执行超时（{retry.timeout_seconds:.1f} 秒）。",
                    "ToolTimeout",
                )
            else:
                result = ToolResult(False, "工具执行失败。", last_error)
        if server_name is not None:
            self._resilience.record(server_name, succeeded=result.ok)
        return result
