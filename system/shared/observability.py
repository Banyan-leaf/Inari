#!/usr/bin/env python3
# Inari · 结构化事件日志：JSON Lines，带 request_id，敏感字段自动脱敏
# 文件：system/shared/observability.py
# 版本：随 Inari 仓库统一管理
# 依赖：contextvars, datetime, json, logging, logging.handlers, nonebot.log, os, pathlib, typing, uuid
# 联动：被 composition.bootstrap, tests.unit.test_observability, units.AuditUnit.service, units.ChatUnit.service, units.ToolUnit.external 导入
# 层级：Shared — 配置与公共设施
"""结构化事件日志：JSON Lines，带 request_id，敏感字段自动脱敏。"""

from __future__ import annotations

from contextvars import ContextVar, Token
from datetime import datetime, timezone
import json
import logging
from logging.handlers import RotatingFileHandler
import os
from pathlib import Path
from typing import Any
from uuid import UUID

_request_id: ContextVar[str | None] = ContextVar("inari_request_id", default=None)
_event_logger = logging.getLogger("inari.events")
_event_logger.setLevel(logging.INFO)
_event_logger.propagate = False
_event_logger.addHandler(logging.NullHandler())
_configured = False

_SECRET_PARTS = (
    "password",
    "token",
    "secret",
    "api_key",
    "apikey",
    "authorization",
    "cookie",
    "credential",
)


# ============================================================================
# 1. 主要实现
# ============================================================================
def set_request_id(value: str) -> Token:
    """set_request_id：实现结构化事件日志：JSON Lines，带 request_id，敏感字段自动脱敏对应逻辑。

    Args:
        value: 参数。（str）

    Returns:
        Token。
    """
    return _request_id.set(value)


def reset_request_id(token: Token) -> None:
    """reset_request_id：实现结构化事件日志：JSON Lines，带 request_id，敏感字段自动脱敏对应逻辑。

    Args:
        token: 参数。（Token）

    Returns:
        None。
    """
    _request_id.reset(token)


def current_request_id() -> str | None:
    """current_request_id：实现结构化事件日志：JSON Lines，带 request_id，敏感字段自动脱敏对应逻辑。

    Returns:
        str | None。
    """
    return _request_id.get()


def _redact_key(key: str) -> bool:
    """_redact_key：结构化事件日志：JSON Lines，带 request_id，敏感字段自动脱敏的内部辅助操作。

    Args:
        key: 参数。（str）

    Returns:
        bool。
    """
    lowered = key.lower()
    # Token usage counters are metrics, not secrets.
    if lowered.endswith(("_tokens", "_token_count", "_token_total")):
        return False
    if lowered in {"tokens", "estimated_tokens", "prompt_tokens", "completion_tokens", "total_tokens", "reasoning_tokens"}:
        return False
    return any(part in lowered for part in _SECRET_PARTS)


def _safe(value: Any, *, depth: int = 0) -> Any:
    """_safe：结构化事件日志：JSON Lines，带 request_id，敏感字段自动脱敏的内部辅助操作。

    Args:
        value: 参数。（Any）
        depth: 参数。（int）

    Returns:
        Any。
    """
    if depth > 3:
        return "<nested>"
    if isinstance(value, (str, int, float, bool)) or value is None:
        if isinstance(value, str) and len(value) > 500:
            return value[:497] + "..."
        return value
    if isinstance(value, (datetime,)):
        return value.isoformat()
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, dict):
        return {
            str(key): (
                "<redacted>"
                if _redact_key(str(key))
                else _safe(item, depth=depth + 1)
            )
            for key, item in value.items()
        }
    if isinstance(value, (list, tuple, set)):
        return [_safe(item, depth=depth + 1) for item in list(value)[:50]]
    return str(value)


class _JsonFormatter(logging.Formatter):
    """_JsonFormatter：结构化事件日志：JSON Lines，带 request_id，敏感字段自动脱敏。"""
    def format(self, record: logging.LogRecord) -> str:
        """format：实现结构化事件日志：JSON Lines，带 request_id，敏感字段自动脱敏对应逻辑。

        Args:
            record: 参数。（logging.LogRecord）

        Returns:
            str。
        """
        payload = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "event": getattr(record, "event", "log"),
            "request_id": getattr(record, "request_id", None)
            or current_request_id(),
            "fields": _safe(getattr(record, "fields", {})),
        }
        return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


def configure_event_logging(path: str | None = None) -> None:
    """configure_event_logging：实现结构化事件日志：JSON Lines，带 request_id，敏感字段自动脱敏对应逻辑。

    Args:
        path: 参数。（str | None）

    Returns:
        None。
    """
    global _configured
    if _configured:
        return
    target = path or os.getenv("EVENT_LOG_PATH", "/shared/inari-events.jsonl")
    output = Path(target)
    try:
        output.parent.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(
            output,
            maxBytes=10 * 1024 * 1024,
            backupCount=5,
            encoding="utf-8",
        )
        handler.setFormatter(_JsonFormatter())
        _event_logger.addHandler(handler)
        _configured = True
    except OSError as exc:
        # Event logging must never break the chat path.
        logging.getLogger(__name__).warning(
            "event log initialization failed: %s", type(exc).__name__
        )


_framework_log_configured = False


class _FrameworkFormatter(logging.Formatter):
    """_FrameworkFormatter：结构化事件日志：JSON Lines，带 request_id，敏感字段自动脱敏。"""
    def format(self, record: logging.LogRecord) -> str:
        """format：实现结构化事件日志：JSON Lines，带 request_id，敏感字段自动脱敏对应逻辑。

        Args:
            record: 参数。（logging.LogRecord）

        Returns:
            str。
        """
        payload = {
            "ts": datetime.now(timezone.utc).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "message": record.getMessage(),
            "request_id": getattr(record, "request_id", None) or current_request_id(),
            "source_module": getattr(record, "source_module", None),
            "source_function": getattr(record, "source_function", None),
            "source_line": getattr(record, "source_line", None),
        }
        return json.dumps(payload, ensure_ascii=False, separators=(",", ":"))


def configure_framework_logging(path: str | None = None) -> None:
    """为 NoneBot/loguru 框架日志增加带 request_id 的 JSONL 文件 sink。"""

    global _framework_log_configured
    if _framework_log_configured:
        return
    try:
        from nonebot.log import logger as framework_logger

        target = path or os.getenv(
            "FRAMEWORK_LOG_PATH", "/shared/inari-framework.jsonl"
        )
        Path(target).parent.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(
            target,
            maxBytes=10 * 1024 * 1024,
            backupCount=5,
            encoding="utf-8",
        )
        handler.setFormatter(_FrameworkFormatter())
        file_logger = logging.getLogger("inari.framework")
        file_logger.setLevel(logging.INFO)
        file_logger.propagate = False
        if not file_logger.handlers:
            file_logger.addHandler(handler)
        else:
            handler.close()
            handler = None

        def sink(message) -> None:
            record = message.record
            file_logger.info(
                record["message"],
                extra={
                    "request_id": current_request_id(),
                    "source_module": record["module"],
                    "source_function": record["function"],
                    "source_line": record["line"],
                },
            )

        framework_logger.add(sink, level="INFO", enqueue=True)
        if handler is not None:
            _framework_log_configured = True
        else:
            _framework_log_configured = True
    except Exception as exc:  # noqa: BLE001 - logging must not break startup
        logging.getLogger(__name__).warning(
            "framework JSON log initialization failed: %s", type(exc).__name__
        )


def emit_event(event: str, **fields: Any) -> None:
    """emit_event：实现结构化事件日志：JSON Lines，带 request_id，敏感字段自动脱敏对应逻辑。

    Args:
        event: 参数。（str）
        fields: 可变关键字参数。

    Returns:
        None。
    """
    if not _configured:
        return
    request_id = fields.pop("request_id", None) or current_request_id()
    try:
        _event_logger.info(
            "",
            extra={
                "event": event,
                "request_id": request_id,
                "fields": fields,
            },
        )
    except Exception:
        # Observability must never break the business path.
        pass
