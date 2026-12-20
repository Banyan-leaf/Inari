"""Shared contracts and response helpers for Admin HTTP route groups."""

from __future__ import annotations

import json
from typing import Any, Awaitable, Callable, Protocol, cast

from quart import Response


AdminHandler = Callable[[Any], Awaitable[Response]]
AdminAuthGuard = Callable[[Any], Response | None]


class AdminRouteRegistrar(Protocol):
    """Register a single compatibility handler on the driving adapter."""

    def __call__(
        self,
        path: str,
        method: str,
        name: str,
        handler: AdminHandler,
    ) -> None: ...


def json_response(payload: Any, status_code: int = 200) -> Response:
    return Response(
        json.dumps(payload, ensure_ascii=False),
        status=status_code,
        headers={
            "content-type": "application/json; charset=utf-8",
            "cache-control": "no-store",
        },
    )


def ok_response(data: Any) -> Response:
    return json_response({"ok": True, "data": data})


def error_response(status_code: int, message: str) -> Response:
    return json_response({"ok": False, "error": message}, status_code)


def request_body(request: Any) -> dict[str, Any]:
    json_payload: Any = request.json
    if isinstance(json_payload, dict):
        return cast(dict[str, Any], json_payload)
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
            return cast(dict[str, Any], parsed)
    raise ValueError("body must be a JSON object")


def bounded_limit(
    value: str | None,
    default: int,
    minimum: int,
    maximum: int,
) -> int:
    if value is None or not value.strip():
        return default
    try:
        parsed = int(value)
    except ValueError as exc:
        raise ValueError("limit/limit-like parameter must be an integer") from exc
    return max(minimum, min(maximum, parsed))
