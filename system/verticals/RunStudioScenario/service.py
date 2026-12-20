"""Run Studio command validation, sequencing and user-facing error handling."""

from __future__ import annotations

import logging
from typing import Any

from core.router.commands import parse_command
from ports.audit import AuditPort
from ports.run_studio import (
    RunStudioDeliveryPort,
    RunStudioProvisioningError,
    RunStudioProvisioningPort,
    RunStudioRequest,
)

logger = logging.getLogger(__name__)

RUN_STUDIO_HELP_TEXT = (
    "Run-Studio 使用规则：\n"
    "1. /Run-Studio-Get：我会 @你 回复“好的”，用你的 QQ 号作为水印生成专属 Run-Studio 副本"
    "（文件夹名包含你的群昵称和 QQ 号），压缩成 zip 后 @你 并发送给你。\n"
    "2. 下载并解压 zip，按里面的《激活说明.txt》启动 Run Studio，在授权激活页复制“请求码/邀请码”。\n"
    "3. /Run-Studio-Check <邀请码/请求码>：把激活页复制的邀请码/请求码放在命令后面发送。"
    "我会 @你 回复“好的”，为该 QQ 的专属副本生成 license.json 授权文件，并 @你 发送给你。\n"
    "4. 打开 license.json 复制全部内容，粘贴到激活页的“授权文件内容”框，点击“导入授权”即可。\n"
    "注意：先完成 /Run-Studio-Get，再使用 /Run-Studio-Check；邀请码/请求码对应你当前 QQ 的专属副本。"
    "群聊需要 @稻荷、文本 @稻荷 前缀或引用我的消息触发，私聊直接发送即可。\n"
    "发送 /Run-Studio-Help 可再次查看本说明。"
)


class RunStudioScenario:
    """Handle Run Studio commands without depending on AstrBot event types."""

    _COMMANDS = {
        "run-studio-help",
        "run-studio-get",
        "run-studio-check",
    }

    def __init__(
        self,
        provisioner: RunStudioProvisioningPort,
        *,
        audit: AuditPort | None = None,
    ) -> None:
        self._provisioner = provisioner
        self._audit = audit

    async def handle(
        self,
        request: RunStudioRequest,
        delivery: RunStudioDeliveryPort,
    ) -> bool:
        if not self._provisioner.enabled or request.from_self:
            return False
        if request.is_group and not (request.mentioned_bot or request.reply_to_bot):
            return False
        parsed = parse_command(request.text, request.command_prefixes)
        if not parsed or parsed[0] not in self._COMMANDS:
            return False

        command, arguments = parsed
        request_code = "".join(arguments).strip()
        if command == "run-studio-help":
            await delivery.send_text(request.user_id, RUN_STUDIO_HELP_TEXT)
            return True
        if command == "run-studio-check" and not request_code:
            await delivery.send_text(
                request.user_id,
                "用法：/Run-Studio-Check <邀请码/请求码>",
            )
            return True

        await delivery.send_text(request.user_id, "好的")
        try:
            if command == "run-studio-get":
                package = await self._provisioner.create_package(
                    qq=request.user_id,
                    group_nickname=self._display_name(request),
                )
                await delivery.send_file(
                    request.user_id,
                    f"Run-Studio 专属文件已生成：{package.zip_name}",
                    package.zip_path,
                    package.zip_name,
                )
                await self._record_audit(
                    request,
                    action="run_studio_package",
                    status="succeeded",
                    detail={"file_name": package.zip_name},
                )
            else:
                license_file = await self._provisioner.sign_license(
                    qq=request.user_id,
                    request_code=request_code,
                )
                await delivery.send_file(
                    request.user_id,
                    "邀请码已验证，这是你的授权文件：",
                    license_file.license_path,
                    "license.json",
                )
                await self._record_audit(
                    request,
                    action="run_studio_license",
                    status="succeeded",
                    detail={"file_name": "license.json"},
                )
        except RunStudioProvisioningError as exc:
            logger.warning("Run-Studio command failed: %s", exc)
            await self._record_audit(
                request,
                action=self._audit_action(command),
                status="failed",
                detail={"error": str(exc)[:220]},
            )
            await delivery.send_text(request.user_id, f"处理失败：{exc}")
        except Exception:
            logger.exception("Run-Studio command crashed")
            await self._record_audit(
                request,
                action=self._audit_action(command),
                status="failed",
                detail={"error": "internal_error"},
            )
            await delivery.send_text(request.user_id, "处理失败，请稍后再试。")
        return True

    @staticmethod
    def _display_name(request: RunStudioRequest) -> str:
        return (
            request.group_card
            or request.nickname
            or request.display_name
            or f"QQ{request.user_id}"
        )

    @staticmethod
    def _audit_action(command: str) -> str:
        return (
            "run_studio_package"
            if command == "run-studio-get"
            else "run_studio_license"
        )

    async def _record_audit(
        self,
        request: RunStudioRequest,
        *,
        action: str,
        status: str,
        detail: dict[str, Any],
    ) -> None:
        if self._audit is None:
            return
        try:
            await self._audit.record_admin(
                actor=request.user_id,
                action=action,
                target=request.user_id,
                status=status,
                detail=detail,
            )
        except Exception:
            logger.exception("Run-Studio audit write failed")
