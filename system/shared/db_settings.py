"""PostgreSQL 连接参数，仅从环境变量读取，避免把密码拼进日志或 DSN 输出。"""

from __future__ import annotations

from dataclasses import dataclass
import os


def _env_int(name: str, default: int) -> int:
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
    host: str
    port: int
    user: str
    password: str
    database: str

    @classmethod
    def from_env(cls) -> "PostgresSettings":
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

    def connect_kwargs(self) -> dict[str, object]:
        return {
            "host": self.host,
            "port": self.port,
            "user": self.user,
            "password": self.password,
            "database": self.database,
        }
