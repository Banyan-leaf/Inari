"""Run Studio provisioning and delivery contracts."""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Protocol


class RunStudioProvisioningError(RuntimeError):
    """A provisioning failure whose message is safe to show to the user."""


@dataclass(frozen=True, slots=True)
class RunStudioPackage:
    zip_path: Path
    zip_name: str


@dataclass(frozen=True, slots=True)
class RunStudioLicense:
    license_path: Path


@dataclass(frozen=True, slots=True)
class RunStudioRequest:
    user_id: str
    text: str
    command_prefixes: tuple[str, ...]
    from_self: bool = False
    is_group: bool = False
    mentioned_bot: bool = False
    reply_to_bot: bool = False
    display_name: str | None = None
    group_card: str | None = None
    nickname: str | None = None


class RunStudioProvisioningPort(Protocol):
    @property
    def enabled(self) -> bool: ...

    async def create_package(
        self, *, qq: str, group_nickname: str
    ) -> RunStudioPackage: ...

    async def sign_license(
        self, *, qq: str, request_code: str
    ) -> RunStudioLicense: ...


class RunStudioDeliveryPort(Protocol):
    async def send_text(self, user_id: str, text: str) -> None: ...

    async def send_file(
        self,
        user_id: str,
        caption: str,
        file_path: Path,
        file_name: str,
    ) -> None: ...
