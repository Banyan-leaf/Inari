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
from typing import Any, Callable, cast

from quart import Quart, Response, request as quart_request

from ports.admin import AdminService
from shared.admin_settings import AdminSettings

from .admin_mcp_routes import register_admin_mcp_routes
from .admin_memory_routes import register_admin_memory_routes
from .admin_config_routes import register_admin_config_routes
from .admin_graph_routes import register_admin_graph_routes
from .admin_tool_routes import register_admin_tool_routes
from .admin_observability_routes import register_admin_observability_routes
from .admin_routes_common import AdminHandler, error_response as _error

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

    runtime = cast(AdminService, _AdminServiceProxy(admin_provider))
    console_dir = Path(settings.console_dir)

    def register(path: str, method: str, name: str, handler: AdminHandler) -> None:
        async def view(**_path_params: str) -> Response:
            raw_body = await quart_request.get_data()
            body = raw_body.encode("utf-8") if isinstance(raw_body, str) else raw_body
            compat = _CompatRequest(quart_request.headers, body, quart_request.args)
            return await handler(compat)

        app.add_url_rule(path, endpoint=name, view_func=view, methods=[method])

    def serve_file(filename: str, content_type: str) -> AdminHandler:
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

    register_admin_observability_routes(register, runtime, auth_or_response)
    register_admin_tool_routes(register, runtime, auth_or_response)
    register_admin_graph_routes(register, runtime, auth_or_response)
    register_admin_config_routes(register, runtime, auth_or_response)
    register_admin_memory_routes(register, runtime, auth_or_response)
    register_admin_mcp_routes(register, runtime, auth_or_response)
    logger.info("M4 admin console/API registered at /admin")
