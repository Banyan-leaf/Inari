#!/usr/bin/env python3
# Inari · 工具元数据：结构化描述、MCP 本地覆盖、schema 检查
# 文件：system/units/ToolUnit/metadata.py
# 版本：随 Inari 仓库统一管理
# 依赖：dataclasses, fnmatch, json, jsonschema, os, pathlib, ports.tools, typing
# 联动：被 tests.unit.test_tool_metadata, units.McpUnit.service, units.ToolUnit.external, units.ToolUnit.manager 导入
# 层级：L2 — 业务单元
"""工具元数据：结构化描述、MCP 本地覆盖、schema 检查。"""

from __future__ import annotations

from dataclasses import replace
from fnmatch import fnmatchcase
import json
import os
from pathlib import Path
from typing import Any, cast

from jsonschema import Draft202012Validator
from ports.tools import ToolExample, ToolManifest

CATEGORY_LABELS: dict[str, str] = {
    "time": "时间/日期",
    "memory": "长期记忆",
    "diagnostics": "诊断/调试",
    "finance": "金融/SEC",
    "documentation": "文档/代码",
    "integration": "第三方集成",
    "search": "检索",
    "productivity": "办公/效率",
    "general": "通用",
}

MAX_TOOL_DESCRIPTION_CHARS = 2000


def _json_object(value: object) -> dict[str, Any]:
    if not isinstance(value, dict):
        return {}
    return {str(key): item for key, item in cast(dict[object, Any], value).items()}


def _json_list(value: object) -> list[object]:
    return cast(list[object], value) if isinstance(value, list) else []


# ============================================================================
# 1. 主要实现
# ============================================================================
def default_metadata_path() -> Path:
    """default_metadata_path：实现工具元数据：结构化描述、MCP 本地覆盖、schema 检查对应逻辑。

    Returns:
        Path。
    """
    return Path(__file__).resolve().parents[2] / "config" / "tool_metadata.json"


def load_tool_overrides(path: str | Path | None = None) -> dict[str, dict[str, Any]]:
    """load_tool_overrides：实现工具元数据：结构化描述、MCP 本地覆盖、schema 检查对应逻辑。

    Args:
        path: 参数。（str | Path | None）

    Returns:
        dict[str, dict[str, Any]]。
    """
    target = Path(path) if path is not None else Path(
        os.getenv("TOOL_METADATA_PATH", str(default_metadata_path()))
    )
    try:
        raw = _json_object(json.loads(target.read_text(encoding="utf-8")))
    except FileNotFoundError:
        return {}
    except Exception:
        return {}
    tools = _json_object(raw.get("tools"))
    return {
        name: _json_object(cast(object, value))
        for name, value in tools.items()
        if isinstance(value, dict)
    }


def resolve_tool_override(
    tool_name: str, overrides: dict[str, dict[str, Any]] | None
) -> dict[str, Any]:
    """resolve_tool_override：实现工具元数据：结构化描述、MCP 本地覆盖、schema 检查对应逻辑。

    Args:
        tool_name: 工具名称。（str）
        overrides: 参数。（dict[str, dict[str, Any]] | None）

    Returns:
        dict[str, Any]。
    """
    if not overrides:
        return {}
    matches: list[tuple[int, int, dict[str, Any]]] = []
    for pattern, data in overrides.items():
        if pattern == tool_name:
            matches.append((2, len(pattern), data))
        elif "*" in pattern and fnmatchcase(tool_name, pattern):
            matches.append((1, len(pattern), data))
    merged: dict[str, Any] = {}
    for _, _, data in sorted(matches, key=lambda item: (item[0], item[1])):
        merged.update(data)
    return merged


def parse_examples(raw: object) -> tuple[ToolExample, ...]:
    """parse_examples：实现工具元数据：结构化描述、MCP 本地覆盖、schema 检查对应逻辑。

    Args:
        raw: 参数。（object）

    Returns:
        tuple[ToolExample, ...]。
    """
    if not isinstance(raw, list):
        return ()
    examples: list[ToolExample] = []
    for item_value in cast(list[object], raw)[:5]:
        item = _json_object(item_value)
        request = str(item.get("request") or "").strip()
        if not request:
            continue
        arguments = item.get("arguments")
        examples.append(
            ToolExample(
                request=request,
                arguments=_json_object(arguments),
            )
        )
    return tuple(examples)


def apply_tool_override(manifest: ToolManifest, override: dict[str, Any]) -> ToolManifest:
    """apply_tool_override：实现工具元数据：结构化描述、MCP 本地覆盖、schema 检查对应逻辑。

    Args:
        manifest: 参数。（ToolManifest）
        override: 参数。（dict[str, Any]）

    Returns:
        ToolManifest。
    """
    if not override:
        return manifest
    values: dict[str, Any] = {}
    for field in ("description", "when_to_use", "when_not_to_use", "returns"):
        if field in override and override[field] is not None:
            values[field] = str(override[field]).strip()
    if "category" in override and str(override["category"]).strip():
        values["category"] = str(override["category"]).strip().lower()
    if "tags" in override and isinstance(override["tags"], list):
        values["tags"] = tuple(
            dict.fromkeys(
                str(tag).strip()
                for tag in _json_list(cast(object, override["tags"]))
                if str(tag).strip()
            )
        )
    if "examples" in override:
        values["examples"] = parse_examples(override["examples"])
    parameter_schemas = override.get("parameter_schemas")
    if isinstance(parameter_schemas, dict) and parameter_schemas:
        parameters = dict(manifest.parameters)
        properties = parameters.get("properties")
        merged_properties = _json_object(properties)
        for name, schema in _json_object(cast(object, parameter_schemas)).items():
            if isinstance(schema, dict):
                merged_properties[str(name)] = schema
        parameters["properties"] = merged_properties
        values["parameters"] = parameters
    return replace(manifest, **values) if values else manifest


def format_tool_description(manifest: ToolManifest) -> str:
    """把结构化元数据渲染成 LLM 可见的工具说明（模型不读取源码注释）。"""

    lines: list[str] = [f"用途：{manifest.description.strip() or manifest.name}"]
    category = CATEGORY_LABELS.get(manifest.category, manifest.category)
    lines.append(f"类别：{category}")
    if manifest.tags:
        lines.append("标签：" + "、".join(manifest.tags))
    if manifest.when_to_use.strip():
        lines.append(f"适用场景：{manifest.when_to_use.strip()}")
    if manifest.when_not_to_use.strip():
        lines.append(f"不适用场景：{manifest.when_not_to_use.strip()}")

    parameters = manifest.parameters
    properties = parameters.get("properties")
    if isinstance(properties, dict) and properties:
        required = {str(item) for item in _json_list(parameters.get("required"))}
        lines.append("参数说明：")
        for name, schema_value in _json_object(cast(object, properties)).items():
            schema = _json_object(schema_value)
            kind = str(schema.get("type") or "any")
            detail = str(schema.get("description") or "未提供字段说明").strip()
            flag = "必填" if name in required else "可选"
            lines.append(f"- {name} ({kind}, {flag})：{detail}")
    else:
        lines.append("参数说明：无参数。")
    if manifest.returns.strip():
        lines.append(f"返回：{manifest.returns.strip()}")
    if manifest.examples:
        example_lines: list[str] = []
        for example in manifest.examples[:3]:
            args = json.dumps(example.arguments, ensure_ascii=False, separators=(",", ":"))
            example_lines.append(f"- 用户：{example.request}；参数：{args}")
        lines.append("示例：\n" + "\n".join(example_lines))
    text = "\n".join(lines)
    if len(text) > MAX_TOOL_DESCRIPTION_CHARS:
        text = text[: MAX_TOOL_DESCRIPTION_CHARS - 1].rstrip() + "…"
    return text


def metadata_warnings(manifest: ToolManifest) -> list[str]:
    """metadata_warnings：实现工具元数据：结构化描述、MCP 本地覆盖、schema 检查对应逻辑。

    Args:
        manifest: 参数。（ToolManifest）

    Returns:
        list[str]。
    """
    warnings: list[str] = []
    if not manifest.description.strip():
        warnings.append("missing_description")
    if not manifest.when_to_use.strip():
        warnings.append("missing_when_to_use")
    try:
        Draft202012Validator.check_schema(manifest.parameters)
    except Exception as exc:  # noqa: BLE001
        warnings.append(f"invalid_parameters_schema:{type(exc).__name__}")
        return warnings
    parameters = manifest.parameters
    properties = parameters.get("properties")
    if isinstance(properties, dict) and properties:
        missing = [
            str(name)
            for name, schema_value in _json_object(cast(object, properties)).items()
            if not str(_json_object(schema_value).get("description") or "").strip()
        ]
        if missing:
            warnings.append("missing_parameter_description:" + ",".join(missing[:5]))
    if not manifest.returns.strip():
        warnings.append("missing_returns")
    return warnings
