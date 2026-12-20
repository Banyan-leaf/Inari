"""Tool inventory, policy and approval routes for the Admin HTTP adapter."""

from __future__ import annotations

import logging
from typing import Any

from quart import Response
from ports.admin import AdminService

from .admin_routes_common import (
    AdminAuthGuard,
    AdminRouteRegistrar,
    bounded_limit,
    error_response,
    ok_response,
    request_body,
)

logger = logging.getLogger(__name__)


def register_admin_tool_routes(
    register: AdminRouteRegistrar,
    runtime: AdminService,
    authorize: AdminAuthGuard,
) -> None:
    """Register tool management endpoints without changing their contract."""

    async def api_approvals(request: Any) -> Response:
        if (denied := authorize(request)) is not None:
            return denied
        try:
            return ok_response(
                await runtime.admin_tool_approvals(
                    status=request.url.query.get("status") or None,
                    limit=bounded_limit(request.url.query.get("limit"), 100, 1, 200),
                )
            )
        except ValueError as exc:
            return error_response(400, str(exc))
        except Exception:
            logger.exception("admin approvals failed")
            return error_response(503, "approvals unavailable")

    async def api_tool_audit(request: Any) -> Response:
        if (denied := authorize(request)) is not None:
            return denied
        try:
            return ok_response(
                await runtime.admin_tool_audit(
                    bounded_limit(request.url.query.get("limit"), 100, 1, 300)
                )
            )
        except ValueError as exc:
            return error_response(400, str(exc))
        except Exception:
            logger.exception("admin tool audit failed")
            return error_response(503, "tool audit unavailable")

    async def api_tools(request: Any) -> Response:
        if (denied := authorize(request)) is not None:
            return denied
        try:
            return ok_response(await runtime.admin_tools())
        except Exception:
            logger.exception("admin tools failed")
            return error_response(503, "tools unavailable")

    async def api_tool_policies(request: Any) -> Response:
        if (denied := authorize(request)) is not None:
            return denied
        try:
            return ok_response(await runtime.admin_tool_policies())
        except Exception:
            logger.exception("admin tool policies failed")
            return error_response(503, "tool policies unavailable")

    async def api_tool_policy_save(request: Any) -> Response:
        if (denied := authorize(request)) is not None:
            return denied
        try:
            return ok_response(
                await runtime.admin_set_tool_policy(
                    request_body(request), actor="web-admin"
                )
            )
        except ValueError as exc:
            return error_response(400, str(exc))
        except Exception:
            logger.exception("admin tool policy save failed")
            return error_response(503, "tool policy save unavailable")

    async def api_tool_policy_delete(request: Any) -> Response:
        if (denied := authorize(request)) is not None:
            return denied
        try:
            payload = request_body(request)
            scope_type = str(payload.get("scope_type") or "").strip()
            scope_id = str(payload.get("scope_id") or "").strip()
            tool_name = str(payload.get("tool_name") or "").strip()
            if not scope_type or not scope_id or not tool_name:
                raise ValueError("scope_type, scope_id and tool_name are required")
            return ok_response(
                await runtime.admin_delete_tool_policy(
                    scope_type=scope_type,
                    scope_id=scope_id,
                    tool_name=tool_name,
                    actor="web-admin",
                )
            )
        except ValueError as exc:
            return error_response(400, str(exc))
        except Exception:
            logger.exception("admin tool policy delete failed")
            return error_response(503, "tool policy delete unavailable")

    async def api_tool_toggle(request: Any) -> Response:
        if (denied := authorize(request)) is not None:
            return denied
        try:
            payload = request_body(request)
            tool_name = str(payload.get("tool_name") or "")
            enabled = payload.get("enabled")
            if not tool_name or not isinstance(enabled, bool):
                raise ValueError("tool_name and boolean enabled are required")
            return ok_response(
                await runtime.admin_set_tool_enabled(
                    tool_name=tool_name, enabled=enabled, actor="web-admin"
                )
            )
        except ValueError as exc:
            return error_response(400, str(exc))
        except KeyError:
            return error_response(404, "tool not found")
        except Exception:
            logger.exception("admin tool toggle failed")
            return error_response(503, "tool toggle unavailable")

    async def api_approve(request: Any) -> Response:
        if (denied := authorize(request)) is not None:
            return denied
        try:
            payload = request_body(request)
            approval_id = str(payload.get("approval_id") or "")
            if not approval_id:
                raise ValueError("approval_id is required")
            confirmation_code = str(payload.get("confirmation_code") or "").strip() or None
            return ok_response(
                await runtime.admin_approve_tool(
                    approval_id,
                    actor="web-admin",
                    confirmation_code=confirmation_code,
                )
            )
        except ValueError as exc:
            return error_response(400, str(exc))
        except Exception:
            logger.exception("admin approve tool failed")
            return error_response(503, "approve unavailable")

    async def api_deny(request: Any) -> Response:
        if (denied := authorize(request)) is not None:
            return denied
        try:
            payload = request_body(request)
            approval_id = str(payload.get("approval_id") or "")
            if not approval_id:
                raise ValueError("approval_id is required")
            return ok_response(await runtime.admin_deny_tool(approval_id, actor="web-admin"))
        except ValueError as exc:
            return error_response(400, str(exc))
        except Exception:
            logger.exception("admin deny tool failed")
            return error_response(503, "deny unavailable")

    register("/admin/api/tool-approvals", "GET", "inari-admin-api-approvals", api_approvals)
    register("/admin/api/tool-audit", "GET", "inari-admin-api-tool-audit", api_tool_audit)
    register("/admin/api/tools", "GET", "inari-admin-api-tools", api_tools)
    register("/admin/api/tool-policies", "GET", "inari-admin-api-tool-policies", api_tool_policies)
    register("/admin/api/tool-policies", "POST", "inari-admin-api-tool-policy-save", api_tool_policy_save)
    register(
        "/admin/api/tool-policies/delete",
        "POST",
        "inari-admin-api-tool-policy-delete",
        api_tool_policy_delete,
    )
    register("/admin/api/tools/toggle", "POST", "inari-admin-api-tool-toggle", api_tool_toggle)
    register("/admin/api/tool-approvals/approve", "POST", "inari-admin-api-approve", api_approve)
    register("/admin/api/tool-approvals/deny", "POST", "inari-admin-api-deny", api_deny)
