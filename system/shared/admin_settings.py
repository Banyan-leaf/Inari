#!/usr/bin/env python3
# Inari · M4 管理台配置；Token 不进入 repr
# 文件：system/shared/admin_settings.py
# 版本：随 Inari 仓库统一管理
# 依赖：dataclasses, os
# 联动：被 adapters.driving.http.admin, composition.bootstrap, composition.runtime, units.AdminUnit.service 导入
# 层级：Shared — 配置与公共设施
"""M4 管理台配置；Token 不进入 repr。"""

from __future__ import annotations

from dataclasses import dataclass, field
import os


# ============================================================================
# 1. 主要实现
# ============================================================================
def _env_bool(name: str, default: bool) -> bool:
    """_env_bool：M4 管理台配置；Token 不进入 repr的内部辅助操作。

    Args:
        name: 名称。（str）
        default: 参数。（bool）

    Returns:
        bool。
    """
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
    """AdminSettings：M4 管理台配置；Token 不进入 repr。"""
    enabled: bool = True
    api_token: str = field(default="", repr=False)
    console_dir: str = "/app/frontend/console"
    eval_report_path: str = "/shared/memory_eval_report.json"
    acceptance_report_path: str = "/shared/m4_acceptance_report.json"

    @classmethod
    def from_env(cls) -> "AdminSettings":
        """from_env：实现M4 管理台配置；Token 不进入 repr对应逻辑。

        Returns:
            'AdminSettings'。
        """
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
