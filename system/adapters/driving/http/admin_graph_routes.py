"""Graph review routes for the Admin HTTP adapter."""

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


def register_admin_graph_routes(
    register: AdminRouteRegistrar,
    runtime: AdminService,
    authorize: AdminAuthGuard,
) -> None:
    async def api_graph_pending(request: Any) -> Response:
        if (denied := authorize(request)) is not None:
            return denied
        try:
            return ok_response(
                await runtime.admin_graph_pending(
                    bounded_limit(request.url.query.get("limit"), 50, 1, 200)
                )
            )
        except ValueError as exc:
            return error_response(400, str(exc))
        except Exception:
            logger.exception("admin graph pending failed")
            return error_response(503, "graph pending unavailable")

    async def api_graph_review(request: Any) -> Response:
        if (denied := authorize(request)) is not None:
            return denied
        try:
            payload = request_body(request)
            relation_id = str(payload.get("relation_id") or "").strip()
            approve = payload.get("approve")
            if not relation_id or not isinstance(approve, bool):
                raise ValueError("relation_id and boolean approve are required")
            return ok_response(
                await runtime.admin_graph_review(
                    relation_id, approve=approve, actor="web-admin"
                )
            )
        except (ValueError, TypeError) as exc:
            return error_response(400, str(exc))
        except Exception:
            logger.exception("admin graph review failed")
            return error_response(503, "graph review unavailable")

    register("/admin/api/graph/pending", "GET", "inari-admin-api-graph-pending", api_graph_pending)
    register("/admin/api/graph/review", "POST", "inari-admin-api-graph-review", api_graph_review)
