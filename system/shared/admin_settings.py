"""M4 管理台配置；Token 不进入 repr。"""

from __future__ import annotations

from dataclasses import dataclass, field
import os


def _env_bool(name: str, default: bool) -> bool:
    raw = os.getenv(name)
    if raw is None or not raw.strip():
        return default
    normalized = raw.strip().lower()
    if normalized in {"1", "true", "yes", "on"}:
        return True
    if normalized in {"0", "false", "no", "off"}:
        return False
    raise RuntimeError(f"{name} must be a boolean")


@dataclass(frozen=True, slots=True)
class AdminSettings:
    enabled: bool = True
    api_token: str = field(default="", repr=False)
    console_dir: str = "/app/frontend/console"
    eval_report_path: str = "/shared/memory_eval_report.json"
    acceptance_report_path: str = "/shared/m4_acceptance_report.json"

    @classmethod
    def from_env(cls) -> "AdminSettings":
        return cls(
            enabled=_env_bool("ADMIN_UI_ENABLED", True),
            api_token=os.getenv("ADMIN_API_TOKEN", "").strip(),
            console_dir=os.getenv("ADMIN_CONSOLE_DIR", "/app/frontend/console").strip()
            or "/app/frontend/console",
            eval_report_path=os.getenv(
                "ADMIN_EVAL_REPORT_PATH", "/shared/memory_eval_report.json"
            ).strip()
            or "/shared/memory_eval_report.json",
            acceptance_report_path=os.getenv(
                "ADMIN_ACCEPTANCE_REPORT_PATH", "/shared/m4_acceptance_report.json"
            ).strip()
            or "/shared/m4_acceptance_report.json",
        )
