#!/usr/bin/env python3
# Inari · M4 管理台与 Admin API（Bearer Token，仅内部网络暴露）
# 文件：system/adapters/driving/http/admin.py
# 版本：随 Inari 仓库统一管理
# 依赖：hmac, json, logging, pathlib, quart, ports.admin, shared.admin_settings, typing
# 联动：被 AstrBot 插件导入
# 层级：Adapter — Driving / http
"""M4 管理台与 Admin API（Bearer Token，仅内部网络暴露）。"""

from __future__ import annotations

import hmac
import json
import logging
from pathlib import Path
from typing import Any, Callable

from quart import Quart, Response, request as quart_request

from ports.admin import AdminService
from shared.admin_settings import AdminSettings

logger = logging.getLogger(__name__)


# ============================================================================
# 1. 主要实现
# ============================================================================
class _AdminServiceProxy:
    """Resolve the live admin service at request time without importing composition."""

    def __init__(self, provider: Callable[[], AdminService | None]) -> None:
        """初始化实例。"""
        self._provider = provider

    def __getattr__(self, name: str) -> Any:
        """__getattr__：M4 管理台与 Admin API（Bearer Token，仅内部网络暴露）的内部辅助操作。

        Args:
            name: 名称。（str）

        Returns:
            Any。
        """
        service = self._provider()
        if service is None:
            raise RuntimeError("admin service unavailable")
        return getattr(service, name)


def _json(payload: Any, status_code: int = 200) -> Response:
    """_json：M4 管理台与 Admin API（Bearer Token，仅内部网络暴露）的内部辅助操作。

    Args:
        payload: 参数。（Any）
        status_code: 参数。（int）

    Returns:
        Response。
    """
    return Response(
        json.dumps(payload, ensure_ascii=False),
        status=status_code,
        headers={
            "content-type": "application/json; charset=utf-8",
            "cache-control": "no-store",
        },
    )


def _ok(data: Any) -> Response:
    """_ok：M4 管理台与 Admin API（Bearer Token，仅内部网络暴露）的内部辅助操作。

    Args:
        data: 参数。（Any）

    Returns:
        Response。
    """
    return _json({"ok": True, "data": data})


def _error(status_code: int, message: str) -> Response:
    """_error：M4 管理台与 Admin API（Bearer Token，仅内部网络暴露）的内部辅助操作。

    Args:
        status_code: 参数。（int）
        message: 参数。（str）

    Returns:
        Response。
    """
    return _json({"ok": False, "error": message}, status_code)


def _authorized(request: Any, settings: AdminSettings) -> tuple[bool, int, str | None]:
    """_authorized：M4 管理台与 Admin API（Bearer Token，仅内部网络暴露）的内部辅助操作。

    Args:
        request: 标准化请求对象。（Request）
        settings: 配置对象。（AdminSettings）

    Returns:
        tuple[bool, int, str | None]。
    """
    if not settings.enabled:
        return False, 503, "admin disabled"
    if not settings.api_token:
        return False, 503, "admin token is not configured"
    actual = request.headers.get("authorization", "")
    expected = f"Bearer {settings.api_token}"
    if not hmac.compare_digest(actual, expected):
        return False, 401, "unauthorized"
    return True, 200, None


def _body(request: Any) -> dict[str, Any]:
    """_body：M4 管理台与 Admin API（Bearer Token，仅内部网络暴露）的内部辅助操作。

    Args:
        request: 标准化请求对象。（Request）

    Returns:
        dict[str, Any]。
    """
    if isinstance(request.json, dict):
        return request.json
    content = request.content
    if isinstance(content, bytes):
        try:
            content = content.decode("utf-8")
        except UnicodeDecodeError as exc:
            raise ValueError("body must be UTF-8 JSON") from exc
    if isinstance(content, str) and content.strip():
        try:
            parsed = json.loads(content)
        except ValueError as exc:
            raise ValueError("body must be valid JSON") from exc
        if isinstance(parsed, dict):
            return parsed
    raise ValueError("body must be a JSON object")


def _limit(value: str | None, default: int, minimum: int, maximum: int) -> int:
    """_limit：M4 管理台与 Admin API（Bearer Token，仅内部网络暴露）的内部辅助操作。

    Args:
        value: 参数。（str | None）
        default: 参数。（int）
        minimum: 参数。（int）
        maximum: 参数。（int）

    Returns:
        int。
    """
    if value is None or not value.strip():
        return default
    try:
        parsed = int(value)
    except ValueError as exc:
        raise ValueError("limit/limit-like parameter must be an integer") from exc
    return max(minimum, min(maximum, parsed))


class _CompatQuery:
    """把 Quart 的 MultiDict 适配成既有 URL.query 访问方式的最小接口。"""

    def __init__(self, args: Any) -> None:
        self._args = args

    def get(self, key: str, default: Any = None) -> Any:
        return self._args.get(key, default)

    def getlist(self, key: str) -> list[str]:
        return list(self._args.getlist(key))


class _CompatRequest:
    """既有 Admin handler 只依赖 headers / json / content / url.query。"""

    def __init__(self, headers: Any, body: bytes, args: Any) -> None:
        self.headers = headers
        self._content = body
        try:
            parsed = json.loads(body.decode("utf-8")) if body else None
        except (ValueError, UnicodeDecodeError):
            parsed = None
        self.json = parsed
        self.content = body
        self.url = type("_CompatURL", (), {"query": _CompatQuery(args)})()


def register_admin_routes(
    app: Quart,
    admin_provider: Callable[[], AdminService | None],
    settings: AdminSettings,
) -> None:
    """register_admin_routes：实现M4 管理台与 Admin API（Bearer Token，仅内部网络暴露）对应逻辑。

    Args:
        app: Quart 应用。
        admin_provider: 参数。（Callable[[], AdminService | None]）
        settings: 配置对象。（AdminSettings）

    Returns:
        None。
    """
    if not settings.enabled:
        logger.info("M4 admin console/API disabled by ADMIN_UI_ENABLED=false")
        return

    runtime = _AdminServiceProxy(admin_provider)
    console_dir = Path(settings.console_dir)

    def register(path: str, method: str, name: str, handler) -> None:
        async def view(**_path_params: str) -> Response:
            raw_body = await quart_request.get_data()
            compat = _CompatRequest(quart_request.headers, raw_body, quart_request.args)
            return await handler(compat)

        app.add_url_rule(path, endpoint=name, view_func=view, methods=[method])

    def serve_file(filename: str, content_type: str):
        async def handler(_: Any) -> Response:
            target = console_dir / filename
            try:
                content = target.read_text(encoding="utf-8")
            except OSError:
                return _error(404, "console asset not found")
            return Response(
                content,
                status=200,
                headers={
                    "content-type": f"{content_type}; charset=utf-8",
                    "cache-control": "no-store",
                },
            )

        return handler

    index_handler = serve_file("index.html", "text/html")
    for path, name in (("/admin", "inari-admin-index"), ("/admin/", "inari-admin-index-slash")):
        register(path, "GET", name, index_handler)
    register("/admin/app.js", "GET", "inari-admin-app", serve_file("app.js", "application/javascript"))
    register("/admin/styles.css", "GET", "inari-admin-css", serve_file("styles.css", "text/css"))

    def auth_or_response(request: Any) -> Response | None:
        allowed, status, message = _authorized(request, settings)
        if allowed:
            return None
        return _error(status, message or "unauthorized")

    async def api_overview(request: Any) -> Response:
        if (denied := auth_or_response(request)) is not None:
            return denied
        try:
            return _ok(await runtime.admin_overview())
        except Exception:
            logger.exception("admin overview failed")
            return _error(503, "overview unavailable")

    async def api_memories(request: Any) -> Response:
        if (denied := auth_or_response(request)) is not None:
            return denied
        try:
            query = request.url.query
            return _ok(
                await runtime.admin_memories(
                    scope=query.get("scope") or None,
                    subject_user_id=query.get("subject_user_id") or None,
                    include_inactive=(query.get("include_inactive") or "").lower()
                    in {"1", "true", "yes"},
                    limit=_limit(query.get("limit"), 100, 1, 500),
                )
            )
        except ValueError as exc:
            return _error(400, str(exc))
        except Exception:
            logger.exception("admin memories failed")
            return _error(503, "memories unavailable")

    async def api_jobs(request: Any) -> Response:
        if (denied := auth_or_response(request)) is not None:
            return denied
        try:
            return _ok(await runtime.admin_jobs(_limit(request.url.query.get("limit"), 50, 1, 200)))
        except ValueError as exc:
            return _error(400, str(exc))
        except Exception:
            logger.exception("admin jobs failed")
            return _error(503, "jobs unavailable")

    async def api_approvals(request: Any) -> Response:
        if (denied := auth_or_response(request)) is not None:
            return denied
        try:
            return _ok(
                await runtime.admin_tool_approvals(
                    status=request.url.query.get("status") or None,
                    limit=_limit(request.url.query.get("limit"), 100, 1, 200),
                )
            )
        except ValueError as exc:
            return _error(400, str(exc))
        except Exception:
            logger.exception("admin approvals failed")
            return _error(503, "approvals unavailable")

    async def api_tool_audit(request: Any) -> Response:
        if (denied := auth_or_response(request)) is not None:
            return denied
        try:
            return _ok(await runtime.admin_tool_audit(_limit(request.url.query.get("limit"), 100, 1, 300)))
        except ValueError as exc:
            return _error(400, str(exc))
        except Exception:
            logger.exception("admin tool audit failed")
            return _error(503, "tool audit unavailable")

    async def api_usage(request: Any) -> Response:
        if (denied := auth_or_response(request)) is not None:
            return denied
        try:
            return _ok(await runtime.admin_usage(_limit(request.url.query.get("days"), 7, 1, 90)))
        except ValueError as exc:
            return _error(400, str(exc))
        except Exception:
            logger.exception("admin usage failed")
            return _error(503, "usage unavailable")

    async def api_tools(request: Any) -> Response:
        if (denied := auth_or_response(request)) is not None:
            return denied
        try:
            return _ok(await runtime.admin_tools())
        except Exception:
            logger.exception("admin tools failed")
            return _error(503, "tools unavailable")

    async def api_evaluation(request: Any) -> Response:
        if (denied := auth_or_response(request)) is not None:
            return denied
        try:
            return _ok(await runtime.admin_evaluation())
        except Exception:
            logger.exception("admin evaluation failed")
            return _error(503, "evaluation unavailable")

    async def api_config(request: Any) -> Response:
        if (denied := auth_or_response(request)) is not None:
            return denied
        try:
            return _ok(await runtime.admin_config())
        except Exception:
            logger.exception("admin config failed")
            return _error(503, "config unavailable")

    async def api_config_versions(request: Any) -> Response:
        if (denied := auth_or_response(request)) is not None:
            return denied
        try:
            return _ok(await runtime.admin_config_versions(_limit(request.url.query.get("limit"), 20, 1, 100)))
        except ValueError as exc:
            return _error(400, str(exc))
        except Exception:
            logger.exception("admin config versions failed")
            return _error(503, "config versions unavailable")

    async def api_config_diff(request: Any) -> Response:
        if (denied := auth_or_response(request)) is not None:
            return denied
        try:
            raw_id = request.url.query.get("id")
            if not raw_id:
                raise ValueError("id is required")
            return _ok(await runtime.admin_config_diff(int(raw_id)))
        except ValueError as exc:
            return _error(400, str(exc))
        except Exception:
            logger.exception("admin config diff failed")
            return _error(503, "config diff unavailable")

    async def api_config_rollback(request: Any) -> Response:
        if (denied := auth_or_response(request)) is not None:
            return denied
        try:
            payload = _body(request)
            snapshot_id = int(payload.get("snapshot_id"))
            return _ok(
                await runtime.admin_rollback_config_snapshot(
                    snapshot_id, actor="web-admin"
                )
            )
        except (TypeError, ValueError) as exc:
            return _error(400, str(exc))
        except Exception:
            logger.exception("admin config rollback failed")
            return _error(503, "config rollback unavailable")

    async def api_config_snapshot(request: Any) -> Response:
        if (denied := auth_or_response(request)) is not None:
            return denied
        try:
            return _ok(await runtime.admin_create_config_snapshot(actor="web-admin"))
        except Exception:
            logger.exception("admin config snapshot failed")
            return _error(503, "config snapshot unavailable")

    async def api_admin_audit(request: Any) -> Response:
        if (denied := auth_or_response(request)) is not None:
            return denied
        try:
            return _ok(await runtime.admin_admin_audit(_limit(request.url.query.get("limit"), 100, 1, 200)))
        except ValueError as exc:
            return _error(400, str(exc))
        except Exception:
            logger.exception("admin admin-audit failed")
            return _error(503, "admin audit unavailable")

    async def api_graph_pending(request: Any) -> Response:
        if (denied := auth_or_response(request)) is not None:
            return denied
        try:
            return _ok(
                await runtime.admin_graph_pending(
                    _limit(request.url.query.get("limit"), 50, 1, 200)
                )
            )
        except ValueError as exc:
            return _error(400, str(exc))
        except Exception:
            logger.exception("admin graph pending failed")
            return _error(503, "graph pending unavailable")

    async def api_graph_review(request: Any) -> Response:
        if (denied := auth_or_response(request)) is not None:
            return denied
        try:
            payload = _body(request)
            relation_id = str(payload.get("relation_id") or "").strip()
            approve = payload.get("approve")
            if not relation_id or not isinstance(approve, bool):
                raise ValueError("relation_id and boolean approve are required")
            return _ok(
                await runtime.admin_graph_review(
                    relation_id, approve=approve, actor="web-admin"
                )
            )
        except (ValueError, TypeError) as exc:
            return _error(400, str(exc))
        except Exception:
            logger.exception("admin graph review failed")
            return _error(503, "graph review unavailable")

    async def api_tool_policies(request: Any) -> Response:
        if (denied := auth_or_response(request)) is not None:
            return denied
        try:
            return _ok(await runtime.admin_tool_policies())
        except Exception:
            logger.exception("admin tool policies failed")
            return _error(503, "tool policies unavailable")

    async def api_tool_policy_save(request: Any) -> Response:
        if (denied := auth_or_response(request)) is not None:
            return denied
        try:
            payload = _body(request)
            return _ok(await runtime.admin_set_tool_policy(payload, actor="web-admin"))
        except ValueError as exc:
            return _error(400, str(exc))
        except Exception:
            logger.exception("admin tool policy save failed")
            return _error(503, "tool policy save unavailable")

    async def api_tool_policy_delete(request: Any) -> Response:
        if (denied := auth_or_response(request)) is not None:
            return denied
        try:
            payload = _body(request)
            scope_type = str(payload.get("scope_type") or "").strip()
            scope_id = str(payload.get("scope_id") or "").strip()
            tool_name = str(payload.get("tool_name") or "").strip()
            if not scope_type or not scope_id or not tool_name:
                raise ValueError("scope_type, scope_id and tool_name are required")
            return _ok(
                await runtime.admin_delete_tool_policy(
                    scope_type=scope_type,
                    scope_id=scope_id,
                    tool_name=tool_name,
                    actor="web-admin",
                )
            )
        except ValueError as exc:
            return _error(400, str(exc))
        except Exception:
            logger.exception("admin tool policy delete failed")
            return _error(503, "tool policy delete unavailable")

    async def api_mcp_servers(request: Any) -> Response:
        if (denied := auth_or_response(request)) is not None:
            return denied
        try:
            return _ok(await runtime.admin_mcp_servers())
        except Exception:
            logger.exception("admin mcp servers failed")
            return _error(503, "mcp servers unavailable")

    async def api_mcp_save(request: Any) -> Response:
        if (denied := auth_or_response(request)) is not None:
            return denied
        try:
            payload = _body(request)
            return _ok(await runtime.admin_save_mcp_server(payload, actor="web-admin"))
        except ValueError as exc:
            return _error(400, str(exc))
        except Exception:
            logger.exception("admin mcp save failed")
            return _error(503, "mcp save unavailable")

    async def api_mcp_delete(request: Any) -> Response:
        if (denied := auth_or_response(request)) is not None:
            return denied
        try:
            payload = _body(request)
            name = str(payload.get("name") or "").strip()
            if not name:
                raise ValueError("name is required")
            return _ok(await runtime.admin_delete_mcp_server(name, actor="web-admin"))
        except ValueError as exc:
            return _error(400, str(exc))
        except Exception:
            logger.exception("admin mcp delete failed")
            return _error(503, "mcp delete unavailable")

    async def api_mcp_toggle(request: Any) -> Response:
        if (denied := auth_or_response(request)) is not None:
            return denied
        try:
            payload = _body(request)
            name = str(payload.get("name") or "").strip()
            enabled = payload.get("enabled")
            if not name or not isinstance(enabled, bool):
                raise ValueError("name and boolean enabled are required")
            return _ok(
                await runtime.admin_toggle_mcp_server(
                    name, enabled, actor="web-admin"
                )
            )
        except ValueError as exc:
            return _error(400, str(exc))
        except Exception:
            logger.exception("admin mcp toggle failed")
            return _error(503, "mcp toggle unavailable")

    async def api_mcp_refresh(request: Any) -> Response:
        if (denied := auth_or_response(request)) is not None:
            return denied
        try:
            return _ok(await runtime.admin_refresh_mcp(actor="web-admin"))
        except Exception:
            logger.exception("admin mcp refresh failed")
            return _error(503, "mcp refresh unavailable")

    async def api_memory_update(request: Any) -> Response:
        if (denied := auth_or_response(request)) is not None:
            return denied
        try:
            payload = _body(request)
            scope = str(payload.get("scope") or "").strip()
            memory_id = str(payload.get("memory_id") or "").strip()
            content = str(payload.get("content") or "").strip()
            if not scope or not memory_id or not content:
                raise ValueError("scope, memory_id and content are required")
            return _ok(
                await runtime.admin_update_memory(
                    scope=scope,
                    memory_id=memory_id,
                    content=content,
                    actor="web-admin",
                )
            )
        except (ValueError, TypeError) as exc:
            return _error(400, str(exc))
        except Exception:
            logger.exception("admin memory update failed")
            return _error(503, "memory update unavailable")

    async def api_aliases(request: Any) -> Response:
        if (denied := auth_or_response(request)) is not None:
            return denied
        try:
            query = request.url.query
            return _ok(
                await runtime.admin_user_aliases(
                    subject_user_id=(query.get("subject_user_id") or "").strip() or None,
                    q=(query.get("q") or "").strip() or None,
                    limit=_limit(query.get("limit"), 100, 1, 500),
                )
            )
        except Exception:
            logger.exception("admin aliases failed")
            return _error(503, "aliases unavailable")

    async def api_alias_save(request: Any) -> Response:
        if (denied := auth_or_response(request)) is not None:
            return denied
        try:
            payload = _body(request)
            alias = str(payload.get("alias") or "").strip()
            subject = str(payload.get("subject_user_id") or "").strip()
            if not alias or not subject:
                raise ValueError("alias and subject_user_id are required")
            return _ok(
                await runtime.admin_save_alias(
                    alias=alias, subject_user_id=subject, actor="web-admin"
                )
            )
        except (ValueError, TypeError) as exc:
            return _error(400, str(exc))
        except Exception:
            logger.exception("admin alias save failed")
            return _error(503, "alias save unavailable")

    async def api_alias_delete(request: Any) -> Response:
        if (denied := auth_or_response(request)) is not None:
            return denied
        try:
            payload = _body(request)
            alias = str(payload.get("alias") or "").strip()
            subject = str(payload.get("subject_user_id") or "").strip()
            if not alias or not subject:
                raise ValueError("alias and subject_user_id are required")
            return _ok(
                await runtime.admin_delete_alias(
                    alias=alias, subject_user_id=subject, actor="web-admin"
                )
            )
        except (ValueError, TypeError) as exc:
            return _error(400, str(exc))
        except Exception:
            logger.exception("admin alias delete failed")
            return _error(503, "alias delete unavailable")

    async def api_memory_reindex(request: Any) -> Response:
        if (denied := auth_or_response(request)) is not None:
            return denied
        try:
            payload = _body(request)
            scope = str(payload.get("scope") or "").strip() or None
            force = bool(payload.get("force", False))
            dry_run = bool(payload.get("dry_run", False))
            limit = int(payload.get("limit", 50))
            return _ok(
                await runtime.admin_reindex_embeddings(
                    scope=scope,
                    force=force,
                    dry_run=dry_run,
                    limit=limit,
                    actor="web-admin",
                )
            )
        except (ValueError, TypeError) as exc:
            return _error(400, str(exc))
        except Exception:
            logger.exception("admin memory reindex failed")
            return _error(503, "memory reindex unavailable")

    async def api_memory_deactivate(request: Any) -> Response:
        if (denied := auth_or_response(request)) is not None:
            return denied
        try:
            payload = _body(request)
            scope = str(payload.get("scope") or "")
            memory_id = str(payload.get("memory_id") or "")
            if not scope or not memory_id:
                raise ValueError("scope and memory_id are required")
            return _ok(
                await runtime.admin_deactivate_memory(
                    scope=scope, memory_id=memory_id, actor="web-admin"
                )
            )
        except ValueError as exc:
            return _error(400, str(exc))
        except Exception:
            logger.exception("admin memory deactivate failed")
            return _error(503, "memory deactivate unavailable")

    async def api_tool_toggle(request: Any) -> Response:
        if (denied := auth_or_response(request)) is not None:
            return denied
        try:
            payload = _body(request)
            tool_name = str(payload.get("tool_name") or "")
            enabled = payload.get("enabled")
            if not tool_name or not isinstance(enabled, bool):
                raise ValueError("tool_name and boolean enabled are required")
            return _ok(
                await runtime.admin_set_tool_enabled(
                    tool_name=tool_name, enabled=enabled, actor="web-admin"
                )
            )
        except ValueError as exc:
            return _error(400, str(exc))
        except KeyError:
            return _error(404, "tool not found")
        except Exception:
            logger.exception("admin tool toggle failed")
            return _error(503, "tool toggle unavailable")

    async def api_approve(request: Any) -> Response:
        if (denied := auth_or_response(request)) is not None:
            return denied
        try:
            payload = _body(request)
            approval_id = str(payload.get("approval_id") or "")
            if not approval_id:
                raise ValueError("approval_id is required")
            confirmation_code = str(payload.get("confirmation_code") or "").strip() or None
            return _ok(
                await runtime.admin_approve_tool(
                    approval_id,
                    actor="web-admin",
                    confirmation_code=confirmation_code,
                )
            )
        except ValueError as exc:
            return _error(400, str(exc))
        except Exception:
            logger.exception("admin approve tool failed")
            return _error(503, "approve unavailable")

    async def api_deny(request: Any) -> Response:
        if (denied := auth_or_response(request)) is not None:
            return denied
        try:
            payload = _body(request)
            approval_id = str(payload.get("approval_id") or "")
            if not approval_id:
                raise ValueError("approval_id is required")
            return _ok(await runtime.admin_deny_tool(approval_id, actor="web-admin"))
        except ValueError as exc:
            return _error(400, str(exc))
        except Exception:
            logger.exception("admin deny tool failed")
            return _error(503, "deny unavailable")

    register("/admin/api/overview", "GET", "inari-admin-api-overview", api_overview)
    register("/admin/api/memories", "GET", "inari-admin-api-memories", api_memories)
    register("/admin/api/jobs", "GET", "inari-admin-api-jobs", api_jobs)
    register("/admin/api/tool-approvals", "GET", "inari-admin-api-approvals", api_approvals)
    register("/admin/api/tool-audit", "GET", "inari-admin-api-tool-audit", api_tool_audit)
    register("/admin/api/usage", "GET", "inari-admin-api-usage", api_usage)
    register("/admin/api/tools", "GET", "inari-admin-api-tools", api_tools)
    register("/admin/api/evaluation", "GET", "inari-admin-api-evaluation", api_evaluation)
    register("/admin/api/admin-audit", "GET", "inari-admin-api-admin-audit", api_admin_audit)
    register("/admin/api/config", "GET", "inari-admin-api-config", api_config)
    register("/admin/api/config-versions", "GET", "inari-admin-api-config-versions", api_config_versions)
    register("/admin/api/config/snapshot", "POST", "inari-admin-api-config-snapshot", api_config_snapshot)
    register("/admin/api/config/diff", "GET", "inari-admin-api-config-diff", api_config_diff)
    register("/admin/api/config/rollback", "POST", "inari-admin-api-config-rollback", api_config_rollback)
    register("/admin/api/graph/pending", "GET", "inari-admin-api-graph-pending", api_graph_pending)
    register("/admin/api/graph/review", "POST", "inari-admin-api-graph-review", api_graph_review)
    register("/admin/api/tool-policies", "GET", "inari-admin-api-tool-policies", api_tool_policies)
    register("/admin/api/tool-policies", "POST", "inari-admin-api-tool-policy-save", api_tool_policy_save)
    register("/admin/api/tool-policies/delete", "POST", "inari-admin-api-tool-policy-delete", api_tool_policy_delete)
    register("/admin/api/mcp/servers", "GET", "inari-admin-api-mcp-servers", api_mcp_servers)
    register("/admin/api/mcp/servers", "POST", "inari-admin-api-mcp-save", api_mcp_save)
    register("/admin/api/mcp/servers/delete", "POST", "inari-admin-api-mcp-delete", api_mcp_delete)
    register("/admin/api/mcp/servers/toggle", "POST", "inari-admin-api-mcp-toggle", api_mcp_toggle)
    register("/admin/api/mcp/refresh", "POST", "inari-admin-api-mcp-refresh", api_mcp_refresh)
    register("/admin/api/memories/update", "POST", "inari-admin-api-memory-update", api_memory_update)
    register("/admin/api/memories/deactivate", "POST", "inari-admin-api-memory-deactivate", api_memory_deactivate)
    register("/admin/api/memories/reindex", "POST", "inari-admin-api-memory-reindex", api_memory_reindex)
    register("/admin/api/aliases", "GET", "inari-admin-api-aliases", api_aliases)
    register("/admin/api/aliases", "POST", "inari-admin-api-alias-save", api_alias_save)
    register("/admin/api/aliases/delete", "POST", "inari-admin-api-alias-delete", api_alias_delete)
    register("/admin/api/tools/toggle", "POST", "inari-admin-api-tool-toggle", api_tool_toggle)
    register("/admin/api/tool-approvals/approve", "POST", "inari-admin-api-approve", api_approve)
    register("/admin/api/tool-approvals/deny", "POST", "inari-admin-api-deny", api_deny)
    logger.info("M4 admin console/API registered at /admin")
