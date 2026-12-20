#!/usr/bin/env python3
# Inari · Run Studio 分发适配器：生成带 QQ 水印的用户副本、打包 zip、签发授权文件
# 文件：system/adapters/driven/run_studio.py
# 版本：随 Inari 仓库统一管理
# 依赖：asyncio, json, os, re, shutil, sys, pathlib
# 联动：被 integrations/astrbot_plugin_inari/main.py 导入
# 层级：Adapter — Driven / run_studio
"""调用 Run-Studio 的 provision_recipient.py，完成用户副本与授权文件生成。"""

from __future__ import annotations

import asyncio
import json
import os
import re
import shutil
import sys
from pathlib import Path
from typing import cast

from ports.run_studio import (
    RunStudioLicense,
    RunStudioPackage,
    RunStudioProvisioningError,
)

BAD_NAME_RE = re.compile(r'[<>:"/\\|?*\x00-\x1f]')
ZW0, ZW1, ZWEND = "\u200b", "\u200c", "\u200d"


RunStudioError = RunStudioProvisioningError


def _safe_component(value: object, fallback: str) -> str:
    text = " ".join(str(value or "").split())
    text = BAD_NAME_RE.sub("_", text).strip(" .")
    return (text[:48].rstrip(" .") or fallback)


def _decode_watermarks(text: str) -> list[str]:
    results: list[str] = []
    bits: list[str] = []
    for char in text:
        if char == ZW0:
            bits.append("0")
        elif char == ZW1:
            bits.append("1")
        elif char == ZWEND:
            data = "".join(bits)
            bits = []
            try:
                results.append(
                    bytes(int(data[i : i + 8], 2) for i in range(0, len(data), 8)).decode("utf-8")
                )
            except Exception:
                pass
        else:
            bits = []
    return results


class RunStudioProvisioner:
    """异步调用 provision_recipient.py，并管理输出目录与 zip。"""

    def __init__(
        self,
        *,
        source_dir: str | Path,
        out_dir: str | Path,
        private_key: str | Path,
        script: str | Path,
        enabled: bool = True,
        kid: str = "k1",
    ) -> None:
        self.source_dir = Path(source_dir)
        self.out_dir = Path(out_dir)
        self.private_key = Path(private_key)
        self.script = Path(script)
        self.enabled = enabled
        self.kid = kid
        self._lock = asyncio.Lock()

    @classmethod
    def from_env(cls) -> "RunStudioProvisioner":
        enabled = os.getenv("RUN_STUDIO_ENABLED", "true").strip().lower() in {
            "1", "true", "yes", "on"
        }
        return cls(
            source_dir=os.getenv("RUN_STUDIO_DIR", "/opt/run-studio"),
            out_dir=os.getenv("RUN_STUDIO_OUT_DIR", "/shared/run-studio"),
            private_key=os.getenv(
                "RUN_STUDIO_PRIVATE_KEY", "/run/secrets/run_studio_private.txt"
            ),
            script=os.getenv(
                "RUN_STUDIO_SCRIPT", "/opt/run-studio/provision_recipient.py"
            ),
            enabled=enabled,
            kid=os.getenv("RUN_STUDIO_KID", "k1"),
        )

    async def _run_script(self, *args: str) -> dict[str, object]:
        if not self.enabled:
            raise RunStudioError("Run-Studio 功能未启用。")
        if not self.script.is_file():
            raise RunStudioError("Run-Studio 脚本不存在，请检查挂载。")
        if not self.private_key.is_file():
            raise RunStudioError("Run-Studio 授权私钥不可用，请检查挂载。")
        self.out_dir.mkdir(parents=True, exist_ok=True)
        proc = await asyncio.create_subprocess_exec(
            sys.executable,
            str(self.script),
            *args,
            cwd=str(self.source_dir),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        try:
            stdout, stderr = await asyncio.wait_for(proc.communicate(), timeout=120)
        except asyncio.TimeoutError as exc:
            proc.kill()
            await proc.wait()
            raise RunStudioError("Run-Studio 处理超时。") from exc
        if proc.returncode != 0:
            text = stderr.decode("utf-8", errors="replace").strip().splitlines()
            message = next((line for line in reversed(text) if line.strip()), "Run-Studio 处理失败")
            raise RunStudioError(message[:220])
        lines = [line for line in stdout.decode("utf-8", errors="replace").splitlines() if line.strip()]
        if not lines:
            raise RunStudioError("Run-Studio 脚本没有返回结果。")
        try:
            parsed: object = json.loads(lines[-1])
        except ValueError as exc:
            raise RunStudioError("Run-Studio 脚本输出无效。") from exc
        if not isinstance(parsed, dict):
            raise RunStudioError("Run-Studio 脚本执行失败。")
        result = cast(dict[str, object], parsed)
        if not result.get("ok"):
            raise RunStudioError("Run-Studio 脚本执行失败。")
        return result

    def _folder_name(self, qq: str, group_nickname: str) -> str:
        label = _safe_component(group_nickname, f"QQ{qq}")
        base = f"{label}-{qq}"
        candidate = base
        index = 2
        while (self.out_dir / f"Run-Studio-{candidate}").exists():
            candidate = f"{base}-{index}"
            index += 1
        return candidate

    async def create_package(
        self, *, qq: str, group_nickname: str
    ) -> RunStudioPackage:
        """生成带 QQ 水印的用户目录并打包为 zip。"""

        qq = str(qq).strip()
        if not qq.isdigit():
            raise RunStudioError("QQ 号无效，无法生成 Run-Studio 文件。")
        async with self._lock:
            self.out_dir.mkdir(parents=True, exist_ok=True)
            name = self._folder_name(qq, group_nickname)
            result = await self._run_script(
                "create",
                "--name", name,
                "--recipient-id", qq,
                "--qq", qq,
                "--group-nickname", str(group_nickname or ""),
                "--outdir", str(self.out_dir),
                "--source", str(self.source_dir),
            )
            folder = Path(str(result.get("folder") or "")).resolve()
            if folder.parent != self.out_dir.resolve() or not folder.is_dir():
                raise RunStudioError("Run-Studio 生成目录异常。")
            zip_path = self.out_dir / f"{folder.name}.zip"
            if zip_path.exists():
                zip_path.unlink()
            await asyncio.to_thread(
                shutil.make_archive,
                str(zip_path.with_suffix("")),
                "zip",
                root_dir=str(self.out_dir),
                base_dir=folder.name,
            )
            if not zip_path.is_file():
                raise RunStudioError("Run-Studio 压缩失败。")
            return RunStudioPackage(zip_path=zip_path, zip_name=zip_path.name)

    def _find_latest_folder(self, qq: str) -> Path | None:
        mapping = self.out_dir / "recipient-map.jsonl"
        if mapping.is_file():
            for line in reversed(mapping.read_text(encoding="utf-8").splitlines()):
                try:
                    record = json.loads(line)
                except ValueError:
                    continue
                if (
                    record.get("type") == "create"
                    and str(record.get("recipient_id")) == qq
                ):
                    folder = self.out_dir / str(record.get("folder") or "")
                    if folder.is_dir():
                        return folder
        folders = sorted(
            (p for p in self.out_dir.glob("Run-Studio-*") if p.is_dir()),
            key=lambda p: p.stat().st_mtime,
            reverse=True,
        )
        for folder in folders:
            page = folder / "index.html"
            if not page.is_file():
                continue
            try:
                marks = _decode_watermarks(page.read_text(encoding="utf-8"))
            except OSError:
                continue
            if marks and marks[-1] == qq:
                return folder
        return None

    async def sign_license(
        self, *, qq: str, request_code: str
    ) -> RunStudioLicense:
        """用邀请码 + 私钥给该 QQ 的专属副本签发 license.json。"""

        qq = str(qq).strip()
        code = str(request_code or "").strip()
        if not qq.isdigit():
            raise RunStudioError("QQ 号无效。")
        if not code:
            raise RunStudioError("缺少邀请码，用法：/Run-Studio-Check <邀请码>")
        async with self._lock:
            folder = self._find_latest_folder(qq)
            if folder is None:
                raise RunStudioError("尚未找到你的 Run-Studio 专属副本，请先发送 /Run-Studio-Get。")
            result = await self._run_script(
                "license",
                "--folder", str(folder),
                "--request", code,
                "--private", str(self.private_key),
                "--kid", self.kid,
            )
            license_path = Path(str(result.get("license") or ""))
            if not license_path.is_file():
                raise RunStudioError("授权文件生成失败。")
            return RunStudioLicense(license_path=license_path)
