"""Inbound command use-case port."""

from __future__ import annotations

from typing import Any, Protocol


class CommandScenario(Protocol):
    """Execute a routed command and return user-facing replies."""

    async def dispatch(
        self,
        decision: Any,
        route: Any,
    ) -> list[str]: ...
