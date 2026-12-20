#!/usr/bin/env python3
"""完整工具调用管线协调器。"""

from __future__ import annotations

import asyncio
from collections import deque
from collections.abc import Awaitable, Callable, Iterable
import time
from typing import Any, Protocol, cast
from uuid import UUID

from core.tool_execution import (
    AccessInput,
    decide_access,
    decide_retry,
    evaluate_rate_limit,
    idempotency_key,
)
from jsonschema import Draft202012Validator
from jsonschema.exceptions import ValidationError
from ports.memory import MemoryScope
from ports.tools import Tool, ToolContext, ToolManifest, ToolResult
from shared.tool_settings import ToolSettings
from units.ToolUnit.approval import ApprovalService
from units.ToolUnit.execution import McpResilienceState, ToolExecutionCoordinator

ParseArguments = Callable[
    [object], tuple[dict[str, Any] | None, str, str, str | None]
]
PolicyLookup = Callable[[MemoryScope, str | None, str], dict[str, Any]]
EnabledCheck = Callable[[ToolManifest], bool]
Preview = Callable[[object, int], str]
Audit = Callable[..., Awaitable[None]]


class _ValidationProtocol(Protocol):
    """jsonschema 的运行时能力在第三方类型声明中的最小收窄。"""

    def iter_errors(self, instance: object) -> Iterable[ValidationError]: ...


class ToolCallCoordinator:
    """依次完成访问、验证、幂等、限流、审批、执行和审计。"""

    def __init__(
        self,
        *,
        tools: dict[str, Tool],
        validators: dict[str, Draft202012Validator],
        settings: ToolSettings,
        parse_arguments: ParseArguments,
        policy_for: PolicyLookup,
        is_enabled: EnabledCheck,
        preview: Preview,
        audit: Audit,
        approval: ApprovalService,
        execution: ToolExecutionCoordinator,
        resilience: McpResilienceState,
    ) -> None:
        self._tools = tools
        self._validators = validators
        self._settings = settings
        self._parse_arguments = parse_arguments
        self._policy_for = policy_for
        self._is_enabled = is_enabled
        self._preview = preview
        self._audit = audit
        self._approval = approval
        self._execution = execution
        self._resilience = resilience
        self._rate_windows: dict[tuple[str, str, str], deque[float]] = {}
        self._idempotency_cache: dict[tuple[str, str, str], ToolResult] = {}

    def remove_tools(self, names: set[str]) -> None:
        """清理已卸载工具关联的短期状态。"""

        for key in list(self._idempotency_cache):
            if key[1] in names:
                self._idempotency_cache.pop(key, None)
        for key in list(self._rate_windows):
            if key[2] in names:
                self._rate_windows.pop(key, None)

    async def execute(
        self, name: str, raw_arguments: object, context: ToolContext
    ) -> ToolResult:
        started = time.perf_counter()
        args, preview, arguments_hash, parse_error = self._parse_arguments(
            raw_arguments
        )
        tool = self._tools.get(name)
        if tool is None:
            return await self._reject(
                context, name, arguments_hash, preview, started,
                status="not_found", error_type="ToolNotFound",
                message="工具不存在或当前不可用。",
            )
        policy = self._policy_for(context.scope, context.user_id, name)
        denied = await self._check_access(
            tool, name, policy, context, arguments_hash, preview, started
        )
        if denied is not None:
            return denied
        invalid = await self._validate(
            name, args, parse_error, context, arguments_hash, preview, started
        )
        if invalid is not None or args is None:
            return invalid or ToolResult(False, "工具参数格式不正确。", "InvalidArguments")
        cache_key = idempotency_key(context.request_id, name, arguments_hash)
        cached = await self._cached(
            cache_key, context, name, arguments_hash, preview, started
        )
        if cached is not None:
            return cached
        limited = await self._rate_limit(
            name, policy, context, arguments_hash, preview, started
        )
        if limited is not None:
            return limited
        server_name = self._server_name(tool)
        open_result = await self._check_circuit(
            server_name, context, name, arguments_hash, preview, started
        )
        if open_result is not None:
            return open_result
        approval_id, approval_result = await self._authorize(
            tool, name, policy, context, arguments_hash, preview, started
        )
        if approval_result is not None:
            return approval_result
        result, retry_timeout = await self._execute_and_audit_cancellation(
            tool, name, args, context, server_name, approval_id,
            arguments_hash, preview, started,
        )
        await self._audit_result(
            result, retry_timeout, context, name, arguments_hash, preview,
            approval_id, started,
        )
        if result.ok:
            self._idempotency_cache[cache_key] = result
            if len(self._idempotency_cache) > 512:
                self._idempotency_cache.pop(next(iter(self._idempotency_cache)))
        return result

    async def _check_access(
        self, tool: Tool, name: str, policy: dict[str, Any],
        context: ToolContext, arguments_hash: str, preview: str, started: float,
    ) -> ToolResult | None:
        manifest = tool.manifest
        access = decide_access(AccessInput(
            enabled=self._is_enabled(manifest),
            scope_type=context.scope.type,
            allowed_scopes=manifest.allowed_scopes,
            admin_only=manifest.admin_only,
            is_admin=context.is_admin,
            risk=manifest.risk,
            allowlisted=not self._settings.allowed_tools or name in self._settings.allowed_tools,
            policy_decision=policy["decision"],
        ))
        if access.allowed:
            return None
        return await self._reject(
            context, name, arguments_hash, preview, started,
            status="denied", error_type=access.error_type or "ToolDenied",
            message=access.message,
        )

    async def _validate(
        self, name: str, args: dict[str, Any] | None, parse_error: str | None,
        context: ToolContext, arguments_hash: str, preview: str, started: float,
    ) -> ToolResult | None:
        if args is None or parse_error is not None:
            return await self._reject(
                context, name, arguments_hash, preview, started,
                status="invalid_arguments", error_type=parse_error or "InvalidArguments",
                message="工具参数格式不正确。", result_error_type="InvalidArguments",
            )
        validator = cast(_ValidationProtocol, self._validators[name])
        errors = sorted(
            validator.iter_errors(args),
            key=lambda error: list(error.absolute_path),
        )
        if not errors:
            return None
        first = errors[0]
        path = ".".join(str(part) for part in first.absolute_path) or "arguments"
        detail = self._preview(f"{path}: {first.message}", 200)
        await self._audit_call(
            context, name, arguments_hash, preview, started,
            status="invalid_arguments", error_type="InvalidArguments",
            result_summary=detail,
        )
        return ToolResult(False, f"工具参数校验失败：{detail}", "InvalidArguments")

    async def _cached(
        self, key: tuple[str, str, str], context: ToolContext, name: str,
        arguments_hash: str, preview: str, started: float,
    ) -> ToolResult | None:
        cached = self._idempotency_cache.get(key)
        if cached is None:
            return None
        await self._audit_call(
            context, name, arguments_hash, preview, started,
            status="succeeded", error_type=None,
            result_summary="idempotent reuse",
        )
        return cached

    async def _rate_limit(
        self, name: str, policy: dict[str, Any], context: ToolContext,
        arguments_hash: str, preview: str, started: float,
    ) -> ToolResult | None:
        limit = self._settings.rate_limit_per_minute
        if policy["rate_limit_per_minute"] is not None:
            limit = int(policy["rate_limit_per_minute"])
        if limit <= 0:
            return None
        key = (str(context.scope), context.user_id, name)
        decision = evaluate_rate_limit(
            tuple(self._rate_windows.setdefault(key, deque())),
            now=time.monotonic(), limit=limit,
        )
        self._rate_windows[key] = deque(decision.timestamps)
        if decision.allowed:
            return None
        return await self._reject(
            context, name, arguments_hash, preview, started,
            status="denied", error_type="ToolRateLimited",
            message="工具调用过于频繁，请稍后再试。",
        )

    @staticmethod
    def _server_name(tool: Tool) -> str | None:
        if getattr(tool, "source", "builtin") != "mcp":
            return None
        value = getattr(tool, "server_name", None)
        return str(value) if value else None

    async def _check_circuit(
        self, server_name: str | None, context: ToolContext, name: str,
        arguments_hash: str, preview: str, started: float,
    ) -> ToolResult | None:
        if server_name is None or not self._resilience.is_open(server_name):
            return None
        await self._audit_call(
            context, name, arguments_hash, preview, started,
            status="denied", error_type="McpCircuitOpen",
            result_summary="mcp server circuit open",
        )
        return ToolResult(False, "该 MCP 服务连续失败，暂时熔断，请稍后再试。", "McpCircuitOpen")

    async def _authorize(
        self, tool: Tool, name: str, policy: dict[str, Any],
        context: ToolContext, arguments_hash: str, preview: str, started: float,
    ) -> tuple[UUID | None, ToolResult | None]:
        outcome = await self._approval.authorize(
            tool_name=name, manifest=tool.manifest,
            policy_requires_approval=policy["require_approval"],
            context=context, arguments_hash=arguments_hash,
            arguments_preview=preview,
        )
        if outcome.result is None:
            return outcome.approval_id, None
        required = outcome.result.error_type == "ApprovalRequired"
        await self._audit_call(
            context, name, arguments_hash, preview, started,
            status="approval_required" if required else "denied",
            error_type=outcome.result.error_type,
            approval_id=outcome.approval_id,
            result_summary="waiting for admin approval" if required else None,
        )
        return outcome.approval_id, outcome.result

    async def _execute_and_audit_cancellation(
        self, tool: Tool, name: str, args: dict[str, Any],
        context: ToolContext, server_name: str | None, approval_id: UUID | None,
        arguments_hash: str, preview: str, started: float,
    ) -> tuple[ToolResult, float]:
        retry = decide_retry(
            manifest_timeout_seconds=tool.manifest.timeout_seconds,
            global_timeout_seconds=self._settings.tool_timeout_seconds,
            is_mcp=server_name is not None, risk=tool.manifest.risk,
        )
        try:
            result = await self._execution.execute(
                tool_name=name, tool=tool, arguments=args, context=context,
                server_name=server_name, retry=retry,
            )
            return result, retry.timeout_seconds
        except asyncio.CancelledError:
            task = asyncio.create_task(self._audit_call(
                context, name, arguments_hash, preview, started,
                status="cancelled", error_type="Cancelled",
                approval_id=approval_id,
                result_summary="tool execution cancelled",
            ))
            try:
                await asyncio.shield(task)
            except asyncio.CancelledError:
                pass
            raise

    async def _audit_result(
        self, result: ToolResult, timeout: float, context: ToolContext,
        name: str, arguments_hash: str, preview: str,
        approval_id: UUID | None, started: float,
    ) -> None:
        timed_out = result.error_type == "ToolTimeout"
        await self._audit_call(
            context, name, arguments_hash, preview, started,
            status="timeout" if timed_out else ("succeeded" if result.ok else "failed"),
            error_type=result.error_type, approval_id=approval_id,
            result_summary=(
                f"timeout after {timeout:.1f}s"
                if timed_out else self._preview(result.content, 200)
            ),
        )

    async def _reject(
        self, context: ToolContext, name: str, arguments_hash: str,
        preview: str, started: float, *, status: str, error_type: str,
        message: str, result_error_type: str | None = None,
    ) -> ToolResult:
        await self._audit_call(
            context, name, arguments_hash, preview, started,
            status=status, error_type=error_type,
        )
        return ToolResult(False, message, result_error_type or error_type)

    async def _audit_call(
        self, context: ToolContext, name: str, arguments_hash: str,
        preview: str, started: float, *, status: str,
        error_type: str | None, approval_id: UUID | None = None,
        result_summary: str | None = None,
    ) -> None:
        await self._audit(
            context=context, tool_name=name, arguments_hash=arguments_hash,
            arguments_preview=preview, status=status, approval_id=approval_id,
            error_type=error_type,
            latency_ms=int((time.perf_counter() - started) * 1000),
            result_summary=result_summary,
        )
