#!/usr/bin/env python3
# Inari · 容器健康检查路由（Quart，供 AstrBot 插件进程内 HTTP 服务使用）
# 文件：system/adapters/driving/http/health.py
# 版本：随 Inari 仓库统一管理
# 依赖：quart
# 联动：被 AstrBot 插件导入
# 层级：Adapter — Driving / http
"""容器健康检查路由。"""

from __future__ import annotations

from quart import Quart, Response


async def _health() -> Response:
    return Response("ok", status=200)


def register_health_route(app: Quart) -> None:
    """在 Quart 应用上注册 GET /health。"""

    app.add_url_rule("/health", endpoint="inari-health", view_func=_health, methods=["GET"])
