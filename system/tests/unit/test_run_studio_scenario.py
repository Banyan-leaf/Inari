"""Run Studio scenario sequencing and compatibility tests."""

from __future__ import annotations

from pathlib import Path
import unittest

from ports.run_studio import (
    RunStudioLicense,
    RunStudioPackage,
    RunStudioProvisioningError,
    RunStudioRequest,
)
from verticals.RunStudioScenario.service import RunStudioScenario


class _Provisioner:
    def __init__(self, *, error: Exception | None = None) -> None:
        self.enabled = True
        self.error = error
        self.calls: list[tuple[str, str, str]] = []

    async def create_package(self, *, qq: str, group_nickname: str) -> RunStudioPackage:
        self.calls.append(("create", qq, group_nickname))
        if self.error is not None:
            raise self.error
        return RunStudioPackage(Path("C:/out/package.zip"), "package.zip")

    async def sign_license(self, *, qq: str, request_code: str) -> RunStudioLicense:
        self.calls.append(("license", qq, request_code))
        if self.error is not None:
            raise self.error
        return RunStudioLicense(Path("C:/out/license.json"))


class _Delivery:
    def __init__(self) -> None:
        self.events: list[tuple[object, ...]] = []

    async def send_text(self, user_id: str, text: str) -> None:
        self.events.append(("text", user_id, text))

    async def send_file(
        self,
        user_id: str,
        caption: str,
        file_path: Path,
        file_name: str,
    ) -> None:
        self.events.append(("file", user_id, caption, file_path, file_name))


class _Audit:
    def __init__(self) -> None:
        self.records: list[dict[str, object]] = []

    async def record_admin(self, **kwargs: object) -> None:
        self.records.append(kwargs)


def _request(text: str, **overrides: object) -> RunStudioRequest:
    values: dict[str, object] = {
        "user_id": "12345",
        "text": text,
        "command_prefixes": ("/",),
        "is_group": True,
        "mentioned_bot": True,
        "group_card": "稻荷测试员",
    }
    values.update(overrides)
    return RunStudioRequest(**values)  # type: ignore[arg-type]


class RunStudioScenarioTest(unittest.IsolatedAsyncioTestCase):
    async def test_get_acknowledges_before_generating_and_delivers_zip(self) -> None:
        provisioner = _Provisioner()
        delivery = _Delivery()
        audit = _Audit()

        handled = await RunStudioScenario(provisioner, audit=audit).handle(
            _request("/Run-Studio-Get"), delivery
        )

        self.assertTrue(handled)
        self.assertEqual(provisioner.calls, [("create", "12345", "稻荷测试员")])
        self.assertEqual(delivery.events[0], ("text", "12345", "好的"))
        self.assertEqual(delivery.events[1][0:3], (
            "file", "12345", "Run-Studio 专属文件已生成：package.zip"
        ))
        self.assertEqual(delivery.events[1][-1], "package.zip")
        self.assertEqual(audit.records[0]["action"], "run_studio_package")
        self.assertEqual(audit.records[0]["status"], "succeeded")

    async def test_check_requires_code_and_then_delivers_license(self) -> None:
        provisioner = _Provisioner()
        missing_delivery = _Delivery()
        scenario = RunStudioScenario(provisioner)

        self.assertTrue(
            await scenario.handle(_request("/Run-Studio-Check"), missing_delivery)
        )
        self.assertEqual(
            missing_delivery.events,
            [("text", "12345", "用法：/Run-Studio-Check <邀请码/请求码>")],
        )
        self.assertEqual(provisioner.calls, [])

        delivery = _Delivery()
        self.assertTrue(
            await scenario.handle(_request("/Run-Studio-Check abc 123"), delivery)
        )
        self.assertEqual(provisioner.calls, [("license", "12345", "abc123")])
        self.assertEqual(delivery.events[0], ("text", "12345", "好的"))
        self.assertEqual(delivery.events[1][-1], "license.json")

    async def test_trigger_rules_and_safe_error_translation(self) -> None:
        scenario = RunStudioScenario(
            _Provisioner(error=RunStudioProvisioningError("请先生成副本"))
        )
        ignored_delivery = _Delivery()
        self.assertFalse(
            await scenario.handle(
                _request("/Run-Studio-Get", mentioned_bot=False),
                ignored_delivery,
            )
        )
        self.assertEqual(ignored_delivery.events, [])

        delivery = _Delivery()
        self.assertTrue(await scenario.handle(_request("/Run-Studio-Get"), delivery))
        self.assertEqual(delivery.events[-1], (
            "text", "12345", "处理失败：请先生成副本"
        ))


if __name__ == "__main__":
    unittest.main()
