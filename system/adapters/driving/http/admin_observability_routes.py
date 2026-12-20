"""Operational and audit routes for the Admin HTTP adapter."""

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
)

logger = logging.getLogger(__name__)


def register_admin_observability_routes(
    register: AdminRouteRegistrar,
    runtime: AdminService,
    authorize: AdminAuthGuard,
) -> None:
    """Register operational overview, jobs, usage and audit endpoints."""

    async def api_overview(request: Any) -> Response:
        if (denied := authorize(request)) is not None:
            return denied
        try:
            return ok_response(await runtime.admin_overview())
        except Exception:
            logger.exception("admin overview failed")
            return error_response(503, "overview unavailable")

    async def api_jobs(request: Any) -> Response:
        if (denied := authorize(request)) is not None:
            return denied
        try:
            return ok_response(
                await runtime.admin_jobs(
                    bounded_limit(request.url.query.get("limit"), 50, 1, 200)
                )
            )
        except ValueError as exc:
            return error_response(400, str(exc))
        except Exception:
            logger.exception("admin jobs failed")
            return error_response(503, "jobs unavailable")

    async def api_usage(request: Any) -> Response:
        if (denied := authorize(request)) is not None:
            return denied
        try:
            return ok_response(
                await runtime.admin_usage(
                    bounded_limit(request.url.query.get("days"), 7, 1, 90)
                )
            )
        except ValueError as exc:
            return error_response(400, str(exc))
        except Exception:
            logger.exception("admin usage failed")
            return error_response(503, "usage unavailable")

    async def api_evaluation(request: Any) -> Response:
        if (denied := authorize(request)) is not None:
            return denied
        try:
            return ok_response(await runtime.admin_evaluation())
        except Exception:
            logger.exception("admin evaluation failed")
            return error_response(503, "evaluation unavailable")

    async def api_admin_audit(request: Any) -> Response:
        if (denied := authorize(request)) is not None:
            return denied
        try:
            return ok_response(
                await runtime.admin_admin_audit(
                    bounded_limit(request.url.query.get("limit"), 100, 1, 200)
                )
            )
        except ValueError as exc:
            return error_response(400, str(exc))
        except Exception:
            logger.exception("admin admin-audit failed")
            return error_response(503, "admin audit unavailable")

    register("/admin/api/overview", "GET", "inari-admin-api-overview", api_overview)
    register("/admin/api/jobs", "GET", "inari-admin-api-jobs", api_jobs)
    register("/admin/api/usage", "GET", "inari-admin-api-usage", api_usage)
    register("/admin/api/evaluation", "GET", "inari-admin-api-evaluation", api_evaluation)
    register("/admin/api/admin-audit", "GET", "inari-admin-api-admin-audit", api_admin_audit)
