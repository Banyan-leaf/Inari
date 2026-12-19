#!/usr/bin/env python3
# Inari · 下载并导入 SnowLuma 固定版本 Docker 镜像归档
# 文件：system/scripts/fetch_snowluma_image.py
# 版本：随 Inari 仓库统一管理
# 依赖：hashlib, os, pathlib, platform, subprocess, sys, urllib.request
# 联动：README 部署步骤
# 层级：L4 — 辅助脚本
"""下载并导入 SnowLuma 固定版本 Docker 镜像归档（来自公开归档仓库的 release）。

用法：python3 system/scripts/fetch_snowluma_image.py
镜像 tar 由上游发布产物保存；下载后校验 SHA256 再执行 docker load。
"""

from __future__ import annotations

import hashlib
import platform
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

VERSION = "v2.4.2"
ARCHES = {
    "x86_64": ("amd64", "2c84c9da24e44f75d8f3f7d6ca1289f748fd0ddb0fd33367b27b5a76f91ff5d1"),
    "amd64": ("amd64", "2c84c9da24e44f75d8f3f7d6ca1289f748fd0ddb0fd33367b27b5a76f91ff5d1"),
    "aarch64": ("arm64", "3142343b7c57481f5bbe8ea4222c6ef6e5e07a829d37295edc50b8959820dd14"),
    "arm64": ("arm64", "3142343b7c57481f5bbe8ea4222c6ef6e5e07a829d37295edc50b8959820dd14"),
}
BASE_URL = (
    "https://github.com/XingYunStar/snowluma/releases/download/"
    f"{VERSION}"
)
OUT_DIR = Path(__file__).resolve().parents[2] / "docker" / "images"


def _download(url: str, target: Path) -> None:
    """流式下载，支持用已有前缀断点续传。"""

    have = target.stat().st_size if target.exists() else 0
    headers = {"User-Agent": "inari-local"}
    if have:
        headers["Range"] = f"bytes={have}-"
    req = urllib.request.Request(url, headers=headers)
    try:
        response = urllib.request.urlopen(req, timeout=60)
    except urllib.error.HTTPError as exc:
        if have and exc.code == 416:
            return
        raise
    with response as resp:
        if have and resp.status != 206:
            have = 0
            target.write_bytes(b"")
        mode = "ab" if have else "wb"
        with target.open(mode) as fh:
            while True:
                block = resp.read(1024 * 1024)
                if not block:
                    break
                fh.write(block)


def main() -> int:
    arch_key = platform.machine().lower()
    if arch_key not in ARCHES:
        print(f"unsupported arch: {arch_key}", file=sys.stderr)
        return 1
    arch, expected_hash = ARCHES[arch_key]
    tar_name = f"SnowLuma-{VERSION}-docker-{arch}.tar"
    url = f"{BASE_URL}/{tar_name}"
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    target = OUT_DIR / tar_name
    print(f"downloading {url}", flush=True)
    _download(url, target)

    digest = hashlib.sha256()
    with target.open("rb") as fh:
        for block in iter(lambda: fh.read(4 * 1024 * 1024), b""):
            digest.update(block)
    if digest.hexdigest() != expected_hash:
        print("sha256 mismatch", file=sys.stderr)
        return 1
    print(f"sha256 ok: {expected_hash}", flush=True)
    subprocess.run(["docker", "load", "-i", str(target)], check=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
