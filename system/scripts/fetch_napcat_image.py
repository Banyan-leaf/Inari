#!/usr/bin/env python3
# Inari · 断点并发下载并导入 NapCat 固定版本镜像归档
# 文件：system/scripts/fetch_napcat_image.py
# 版本：随 Inari 仓库统一管理
# 依赖：concurrent.futures, hashlib, os, pathlib, subprocess, sys, time, urllib.request
# 联动：无直接导入方
# 层级：L4 — 辅助脚本
"""断点并发下载并导入 NapCat 固定版本镜像归档。

用法：python3 system/scripts/fetch_napcat_image.py
仅使用标准库；已存在的归档前缀会保留，缺失部分按 Range 分段补齐。
"""

from __future__ import annotations

import concurrent.futures
import hashlib
import os
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

VERSION = "v4.18.42"
ARCH = "amd64"
BASE_URL = (
    "https://github.com/XueyuanPang-Google/NapCatQQ/releases/download/"
    f"{VERSION}"
)
TAR_NAME = f"napcat-docker-{VERSION}-{ARCH}.tar"
TAR_URL = f"{BASE_URL}/{TAR_NAME}"
SHA_URL = f"{BASE_URL}/{TAR_NAME}.sha256"
OUT_DIR = Path(__file__).resolve().parents[2] / "docker" / "images"
OUT_PATH = OUT_DIR / TAR_NAME
SHA_PATH = OUT_DIR / f"{TAR_NAME}.sha256"
WORKERS = 16
CHUNK_BYTES = 4 * 1024 * 1024


# ============================================================================
# 1. 主要实现
# ============================================================================
def remote_size() -> int:
    """remote_size：实现断点并发下载并导入 NapCat 固定版本镜像归档对应逻辑。

    Returns:
        int。
    """
    req = urllib.request.Request(TAR_URL, method="HEAD", headers={"User-Agent": "inari-local"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        return int(resp.headers["Content-Length"])


def download_chunk(start: int, end: int, fd: int) -> int:
    """download_chunk：实现断点并发下载并导入 NapCat 固定版本镜像归档对应逻辑。

    Args:
        start: 参数。（int）
        end: 参数。（int）
        fd: 参数。（int）

    Returns:
        int。
    """
    last_error: Exception | None = None
    for attempt in range(1, 5):
        try:
            req = urllib.request.Request(
                TAR_URL,
                headers={
                    "User-Agent": "inari-local",
                    "Range": f"bytes={start}-{end}",
                },
            )
            with urllib.request.urlopen(req, timeout=60) as resp:
                expected = end - start + 1
                if resp.status != 206:
                    raise RuntimeError(f"unexpected HTTP {resp.status} for range {start}-{end}")
                data = resp.read()
            if len(data) != expected:
                raise RuntimeError(f"short read {len(data)} != {expected}")
            os.pwrite(fd, data, start)
            return len(data)
        except Exception as exc:  # noqa: BLE001 - retry network failures
            last_error = exc
            time.sleep(min(2 * attempt, 8))
    raise RuntimeError(f"chunk {start}-{end} failed: {last_error!r}")


def main() -> int:
    """main：实现断点并发下载并导入 NapCat 固定版本镜像归档对应逻辑。

    Returns:
        int。
    """
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    if not OUT_PATH.exists():
        OUT_PATH.write_bytes(b"")

    total = remote_size()
    have = OUT_PATH.stat().st_size
    if have > total:
        OUT_PATH.write_bytes(b"")
        have = 0
    print(f"archive size={total} existing={have} remaining={total - have}", flush=True)

    if have < total:
        chunks = [
            (start, min(start + CHUNK_BYTES - 1, total - 1))
            for start in range(have, total, CHUNK_BYTES)
        ]
        fd = os.open(OUT_PATH, os.O_RDWR)
        done = 0
        try:
            os.ftruncate(fd, total)
            with concurrent.futures.ThreadPoolExecutor(max_workers=WORKERS) as pool:
                futures = [pool.submit(download_chunk, start, end, fd) for start, end in chunks]
                for fut in concurrent.futures.as_completed(futures):
                    done += fut.result()
                    print(
                        f"downloaded={have + done}/{total} "
                        f"({(have + done) * 100 / total:.1f}%)",
                        flush=True,
                    )
        finally:
            os.close(fd)

    req = urllib.request.Request(SHA_URL, headers={"User-Agent": "inari-local"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        expected_hash = resp.read().decode().split()[0].strip()
    SHA_PATH.write_text(f"{expected_hash}  {TAR_NAME}\n", encoding="utf-8")

    digest = hashlib.sha256()
    with OUT_PATH.open("rb") as fh:
        for block in iter(lambda: fh.read(4 * 1024 * 1024), b""):
            digest.update(block)
    if digest.hexdigest() != expected_hash:
        print("sha256 mismatch", file=sys.stderr)
        return 1
    print(f"sha256 ok: {expected_hash}", flush=True)

    subprocess.run(["docker", "load", "-i", str(OUT_PATH)], check=True)
    print(f"loaded mlikiowa/napcat-docker:{VERSION}", flush=True)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
