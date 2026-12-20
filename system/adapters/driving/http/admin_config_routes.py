"""Configuration snapshot routes for the Admin HTTP adapter."""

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


def register_admin_config_routes(
    register: AdminRouteRegistrar,
    runtime: AdminService,
    authorize: AdminAuthGuard,
) -> None:
    async def api_config(request: Any) -> Response:
        if (denied := authorize(request)) is not None:
            return denied
        try:
            return ok_response(await runtime.admin_config())
        except Exception:
            logger.exception("admin config failed")
            return error_response(503, "config unavailable")

    async def api_config_versions(request: Any) -> Response:
        if (denied := authorize(request)) is not None:
            return denied
        try:
            return ok_response(
                await runtime.admin_config_versions(
                    bounded_limit(request.url.query.get("limit"), 20, 1, 100)
                )
            )
        except ValueError as exc:
            return error_response(400, str(exc))
        except Exception:
            logger.exception("admin config versions failed")
            return error_response(503, "config versions unavailable")

    async def api_config_diff(request: Any) -> Response:
        if (denied := authorize(request)) is not None:
            return denied
        try:
            raw_id = request.url.query.get("id")
            if raw_id is None or not str(raw_id).strip():
                raise ValueError("id is required")
            return ok_response(await runtime.admin_config_diff(int(str(raw_id))))
        except ValueError as exc:
            return error_response(400, str(exc))
        except Exception:
            logger.exception("admin config diff failed")
            return error_response(503, "config diff unavailable")

    async def api_config_rollback(request: Any) -> Response:
        if (denied := authorize(request)) is not None:
            return denied
        try:
            raw_snapshot_id = request_body(request).get("snapshot_id")
            if raw_snapshot_id is None:
                raise ValueError("snapshot_id is required")
            snapshot_id = int(str(raw_snapshot_id))
            return ok_response(
                await runtime.admin_rollback_config_snapshot(snapshot_id, actor="web-admin")
            )
        except (TypeError, ValueError) as exc:
            return error_response(400, str(exc))
        except Exception:
            logger.exception("admin config rollback failed")
            return error_response(503, "config rollback unavailable")

    async def api_config_snapshot(request: Any) -> Response:
        if (denied := authorize(request)) is not None:
            return denied
        try:
            return ok_response(await runtime.admin_create_config_snapshot(actor="web-admin"))
        except Exception:
            logger.exception("admin config snapshot failed")
            return error_response(503, "config snapshot unavailable")

    register("/admin/api/config", "GET", "inari-admin-api-config", api_config)
    register("/admin/api/config-versions", "GET", "inari-admin-api-config-versions", api_config_versions)
    register("/admin/api/config/snapshot", "POST", "inari-admin-api-config-snapshot", api_config_snapshot)
    register("/admin/api/config/diff", "GET", "inari-admin-api-config-diff", api_config_diff)
    register("/admin/api/config/rollback", "POST", "inari-admin-api-config-rollback", api_config_rollback)
