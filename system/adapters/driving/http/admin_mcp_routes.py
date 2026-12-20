"""MCP management routes for the Admin HTTP adapter."""

from __future__ import annotations

import logging
from typing import Any

from quart import Response
from ports.admin import AdminService

from .admin_routes_common import (
    AdminAuthGuard,
    AdminRouteRegistrar,
    error_response,
    ok_response,
    request_body,
)

logger = logging.getLogger(__name__)


def register_admin_mcp_routes(
    register: AdminRouteRegistrar,
    runtime: AdminService,
    authorize: AdminAuthGuard,
) -> None:
    """Register MCP endpoints without changing their compatibility contract."""

    async def api_mcp_servers(request: Any) -> Response:
        if (denied := authorize(request)) is not None:
            return denied
        try:
            return ok_response(await runtime.admin_mcp_servers())
        except Exception:
            logger.exception("admin mcp servers failed")
            return error_response(503, "mcp servers unavailable")

    async def api_mcp_save(request: Any) -> Response:
        if (denied := authorize(request)) is not None:
            return denied
        try:
            payload = request_body(request)
            return ok_response(
                await runtime.admin_save_mcp_server(payload, actor="web-admin")
            )
        except ValueError as exc:
            return error_response(400, str(exc))
        except Exception:
            logger.exception("admin mcp save failed")
            return error_response(503, "mcp save unavailable")

    async def api_mcp_delete(request: Any) -> Response:
        if (denied := authorize(request)) is not None:
            return denied
        try:
            payload = request_body(request)
            name = str(payload.get("name") or "").strip()
            if not name:
                raise ValueError("name is required")
            return ok_response(
                await runtime.admin_delete_mcp_server(name, actor="web-admin")
            )
        except ValueError as exc:
            return error_response(400, str(exc))
        except Exception:
            logger.exception("admin mcp delete failed")
            return error_response(503, "mcp delete unavailable")

    async def api_mcp_toggle(request: Any) -> Response:
        if (denied := authorize(request)) is not None:
            return denied
        try:
            payload = request_body(request)
            name = str(payload.get("name") or "").strip()
            enabled = payload.get("enabled")
            if not name or not isinstance(enabled, bool):
                raise ValueError("name and boolean enabled are required")
            return ok_response(
                await runtime.admin_toggle_mcp_server(
                    name,
                    enabled,
                    actor="web-admin",
                )
            )
        except ValueError as exc:
            return error_response(400, str(exc))
        except Exception:
            logger.exception("admin mcp toggle failed")
            return error_response(503, "mcp toggle unavailable")

    async def api_mcp_refresh(request: Any) -> Response:
        if (denied := authorize(request)) is not None:
            return denied
        try:
            return ok_response(await runtime.admin_refresh_mcp(actor="web-admin"))
        except Exception:
            logger.exception("admin mcp refresh failed")
            return error_response(503, "mcp refresh unavailable")

    register("/admin/api/mcp/servers", "GET", "inari-admin-api-mcp-servers", api_mcp_servers)
    register("/admin/api/mcp/servers", "POST", "inari-admin-api-mcp-save", api_mcp_save)
    register(
        "/admin/api/mcp/servers/delete",
        "POST",
        "inari-admin-api-mcp-delete",
        api_mcp_delete,
    )
    register(
        "/admin/api/mcp/servers/toggle",
        "POST",
        "inari-admin-api-mcp-toggle",
        api_mcp_toggle,
    )
    register("/admin/api/mcp/refresh", "POST", "inari-admin-api-mcp-refresh", api_mcp_refresh)
