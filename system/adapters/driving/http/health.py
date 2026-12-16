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


async def _health(_: Request) -> Response:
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
