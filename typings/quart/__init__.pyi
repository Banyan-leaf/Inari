from typing import Any, Awaitable, Callable, Mapping

class Response:
    status_code: int
    def __init__(
        self,
        response: str | bytes | None = ...,
        status: int | None = ...,
        headers: Mapping[str, str] | None = ...,
    ) -> None: ...

class Quart:
    def __init__(self, import_name: str) -> None: ...
    def add_url_rule(
        self,
        rule: str,
        endpoint: str | None = ...,
        view_func: Callable[..., Awaitable[Any]] | None = ...,
        methods: list[str] | None = ...,
    ) -> None: ...

request: Any
