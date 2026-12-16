#!/usr/bin/env python3
# Inari · 容器健康检查路由
# 文件：system/adapters/driving/http/health.py
# 版本：随 Inari 仓库统一管理
# 依赖：nonebot.drivers
# 联动：被 composition.bootstrap 导入
# 层级：Adapter — Driving / http
"""容器健康检查路由。"""

from __future__ import annotations

from nonebot.drivers import (
    ASGIMixin,
    Driver,
    HTTPServerSetup,
    Request,
    Response,
    URL,
)


# ============================================================================
# 1. 主要实现
# ============================================================================
async def _health(_: Request) -> Response:
    """_health：容器健康检查路由的内部辅助操作。

    Args:
        _: 参数。（Request）

    Returns:
        Response。
    """
    return Response(200, content="ok")


def register_health_route(driver: Driver) -> None:
    """ASGI 驱动下注册 GET /health；配置错用非服务端驱动时在启动期报错。"""

    if not isinstance(driver, ASGIMixin):
        raise RuntimeError("Inari M0 requires an ASGI driver such as DRIVER=~fastapi")

    driver.setup_http_server(
        HTTPServerSetup(
            path=URL("/health"),
            method="GET",
            name="inari-health",
            handle_func=_health,
        )
    )
