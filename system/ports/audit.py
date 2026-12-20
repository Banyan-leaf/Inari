#!/usr/bin/env python3
"""应用层审计端口。"""

from __future__ import annotations

from typing import Any, Protocol


class AuditPort(Protocol):
    """业务用例记录管理审计时依赖的最小能力。"""

    async def record_admin(
        self,
        *,
        actor: str,
        action: str,
        target: str | None,
        status: str,
        detail: dict[str, Any] | None = None,
    ) -> None: ...
