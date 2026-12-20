"""Memory and identity-alias routes for the Admin HTTP adapter."""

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


def register_admin_memory_routes(
    register: AdminRouteRegistrar,
    runtime: AdminService,
    authorize: AdminAuthGuard,
) -> None:
    """Register memory endpoints without changing their compatibility contract."""

    async def api_memories(request: Any) -> Response:
        if (denied := authorize(request)) is not None:
            return denied
        try:
            query = request.url.query
            return ok_response(
                await runtime.admin_memories(
                    scope=query.get("scope") or None,
                    subject_user_id=query.get("subject_user_id") or None,
                    include_inactive=(query.get("include_inactive") or "").lower()
                    in {"1", "true", "yes"},
                    limit=bounded_limit(query.get("limit"), 100, 1, 500),
                )
            )
        except ValueError as exc:
            return error_response(400, str(exc))
        except Exception:
            logger.exception("admin memories failed")
            return error_response(503, "memories unavailable")

    async def api_memory_update(request: Any) -> Response:
        if (denied := authorize(request)) is not None:
            return denied
        try:
            payload = request_body(request)
            scope = str(payload.get("scope") or "").strip()
            memory_id = str(payload.get("memory_id") or "").strip()
            content = str(payload.get("content") or "").strip()
            if not scope or not memory_id or not content:
                raise ValueError("scope, memory_id and content are required")
            return ok_response(
                await runtime.admin_update_memory(
                    scope=scope,
                    memory_id=memory_id,
                    content=content,
                    actor="web-admin",
                )
            )
        except (ValueError, TypeError) as exc:
            return error_response(400, str(exc))
        except Exception:
            logger.exception("admin memory update failed")
            return error_response(503, "memory update unavailable")

    async def api_aliases(request: Any) -> Response:
        if (denied := authorize(request)) is not None:
            return denied
        try:
            query = request.url.query
            return ok_response(
                await runtime.admin_user_aliases(
                    subject_user_id=(query.get("subject_user_id") or "").strip()
                    or None,
                    q=(query.get("q") or "").strip() or None,
                    limit=bounded_limit(query.get("limit"), 100, 1, 500),
                )
            )
        except Exception:
            logger.exception("admin aliases failed")
            return error_response(503, "aliases unavailable")

    async def api_alias_save(request: Any) -> Response:
        if (denied := authorize(request)) is not None:
            return denied
        try:
            payload = request_body(request)
            alias = str(payload.get("alias") or "").strip()
            subject = str(payload.get("subject_user_id") or "").strip()
            if not alias or not subject:
                raise ValueError("alias and subject_user_id are required")
            return ok_response(
                await runtime.admin_save_alias(
                    alias=alias,
                    subject_user_id=subject,
                    actor="web-admin",
                )
            )
        except (ValueError, TypeError) as exc:
            return error_response(400, str(exc))
        except Exception:
            logger.exception("admin alias save failed")
            return error_response(503, "alias save unavailable")

    async def api_alias_delete(request: Any) -> Response:
        if (denied := authorize(request)) is not None:
            return denied
        try:
            payload = request_body(request)
            alias = str(payload.get("alias") or "").strip()
            subject = str(payload.get("subject_user_id") or "").strip()
            if not alias or not subject:
                raise ValueError("alias and subject_user_id are required")
            return ok_response(
                await runtime.admin_delete_alias(
                    alias=alias,
                    subject_user_id=subject,
                    actor="web-admin",
                )
            )
        except (ValueError, TypeError) as exc:
            return error_response(400, str(exc))
        except Exception:
            logger.exception("admin alias delete failed")
            return error_response(503, "alias delete unavailable")

    async def api_memory_reindex(request: Any) -> Response:
        if (denied := authorize(request)) is not None:
            return denied
        try:
            payload = request_body(request)
            scope = str(payload.get("scope") or "").strip() or None
            force = bool(payload.get("force", False))
            dry_run = bool(payload.get("dry_run", False))
            limit = int(payload.get("limit", 50))
            return ok_response(
                await runtime.admin_reindex_embeddings(
                    scope=scope,
                    force=force,
                    dry_run=dry_run,
                    limit=limit,
                    actor="web-admin",
                )
            )
        except (ValueError, TypeError) as exc:
            return error_response(400, str(exc))
        except Exception:
            logger.exception("admin memory reindex failed")
            return error_response(503, "memory reindex unavailable")

    async def api_memory_deactivate(request: Any) -> Response:
        if (denied := authorize(request)) is not None:
            return denied
        try:
            payload = request_body(request)
            scope = str(payload.get("scope") or "")
            memory_id = str(payload.get("memory_id") or "")
            if not scope or not memory_id:
                raise ValueError("scope and memory_id are required")
            return ok_response(
                await runtime.admin_deactivate_memory(
                    scope=scope,
                    memory_id=memory_id,
                    actor="web-admin",
                )
            )
        except ValueError as exc:
            return error_response(400, str(exc))
        except Exception:
            logger.exception("admin memory deactivate failed")
            return error_response(503, "memory deactivate unavailable")

    register("/admin/api/memories", "GET", "inari-admin-api-memories", api_memories)
    register(
        "/admin/api/memories/update",
        "POST",
        "inari-admin-api-memory-update",
        api_memory_update,
    )
    register(
        "/admin/api/memories/deactivate",
        "POST",
        "inari-admin-api-memory-deactivate",
        api_memory_deactivate,
    )
    register(
        "/admin/api/memories/reindex",
        "POST",
        "inari-admin-api-memory-reindex",
        api_memory_reindex,
    )
    register("/admin/api/aliases", "GET", "inari-admin-api-aliases", api_aliases)
    register("/admin/api/aliases", "POST", "inari-admin-api-alias-save", api_alias_save)
    register(
        "/admin/api/aliases/delete",
        "POST",
        "inari-admin-api-alias-delete",
        api_alias_delete,
    )
