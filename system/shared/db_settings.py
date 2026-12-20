#!/usr/bin/env python3
# Inari · PostgreSQL 连接参数，仅从环境变量读取，避免把密码拼进日志或 DSN 输出
# 文件：system/shared/db_settings.py
# 版本：随 Inari 仓库统一管理
# 依赖：dataclasses, os
# 联动：被 composition.bootstrap, composition.runtime, scripts.backfill_graph, scripts.eval_m4, scripts.eval_memory, scripts.migrate, scripts.rebuild_graph_projection 等 导入
# 层级：Shared — 配置与公共设施
"""PostgreSQL 连接参数，仅从环境变量读取，避免把密码拼进日志或 DSN 输出。"""

from __future__ import annotations

from dataclasses import dataclass
import os
from typing import TypedDict


class PostgresConnectKwargs(TypedDict):
    host: str
    port: int
    user: str
    password: str
    database: str


# ============================================================================
# 1. 主要实现
# ============================================================================
def _env_int(name: str, default: int) -> int:
    """_env_int：PostgreSQL 连接参数，仅从环境变量读取，避免把密码拼进日志或 DSN 输出的内部辅助操作。

    Args:
        name: 名称。（str）
        default: 参数。（int）

    Returns:
        int。
    """
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    try:
        value = int(raw)
    except ValueError as exc:
        raise RuntimeError(f"{name} must be an integer") from exc
    if value <= 0:
        raise RuntimeError(f"{name} must be positive")
    return value


@dataclass(frozen=True, slots=True)
class PostgresSettings:
    """PostgresSettings：PostgreSQL 连接参数，仅从环境变量读取，避免把密码拼进日志或 DSN 输出。"""
    host: str
    port: int
    user: str
    password: str
    database: str

    @classmethod
    def from_env(cls) -> "PostgresSettings":
        """from_env：实现PostgreSQL 连接参数，仅从环境变量读取，避免把密码拼进日志或 DSN 输出对应逻辑。

        Returns:
            'PostgresSettings'。
        """
        password = os.getenv("POSTGRES_PASSWORD", "")
        if not password:
            raise RuntimeError("POSTGRES_PASSWORD is required")

        return cls(
            host=os.getenv("POSTGRES_HOST", "postgres"),
            port=_env_int("POSTGRES_PORT", 5432),
            user=os.getenv("POSTGRES_USER", "inari"),
            password=password,
            database=os.getenv("POSTGRES_DB", "inari"),
        )

    def connect_kwargs(self) -> PostgresConnectKwargs:
        """connect_kwargs：实现PostgreSQL 连接参数，仅从环境变量读取，避免把密码拼进日志或 DSN 输出对应逻辑。

        Returns:
            PostgresConnectKwargs。
        """
        return {
            "host": self.host,
            "port": self.port,
            "user": self.user,
            "password": self.password,
            "database": self.database,
        }
