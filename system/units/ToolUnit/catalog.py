#!/usr/bin/env python3
# Inari · 大工具目录：MCP 服务器与 Composio 工具包（接口）的一级目录
# 文件：system/units/ToolUnit/catalog.py
# 版本：随 Inari 仓库统一管理
# 依赖：dataclasses, json, pathlib, typing, units.ToolUnit.metadata
# 联动：被 units.ToolUnit.manager 导入
# 层级：L2 — 业务单元
"""大工具目录：模型先看这一层，再按需异步展开小工具。"""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
from typing import Any, Mapping, cast

from units.ToolUnit.metadata import load_tool_overrides, resolve_tool_override


@dataclass(frozen=True, slots=True)
class BigTool:
    """一级目录中的一个大工具。"""

    key: str
    title: str
    description: str
    tool_count: int | None
    kind: str


def _catalog_path() -> Path:
    return Path(__file__).resolve().parents[2] / "config" / "composio_toolkits.json"


def load_composio_toolkits() -> list[dict[str, Any]]:
    """读取 Inari 专用 Composio 会话启用的工具包目录。"""

    try:
        data = json.loads(_catalog_path().read_text(encoding="utf-8"))
    except Exception:
        return []
    if not isinstance(data, list):
        return []
    return [
        cast(dict[str, Any], item)
        for item in cast(list[object], data)
        if isinstance(item, dict) and cast(dict[str, Any], item).get("slug")
    ]


def build_big_tools(
    tools: Mapping[str, Any], *, include_composio: bool
) -> list[BigTool]:
    """从当前可见的小工具清单反推出大工具目录。

    - 原生 MCP server 各自是一个大工具；
    - Composio 本身是统一入口，按工具包/接口拆成多个大工具。
    """

    overrides = load_tool_overrides()
    counts: dict[str, int] = {}
    for tool in tools.values():
        if getattr(tool, "source", "builtin") != "mcp":
            continue
        server = getattr(tool, "server_name", None)
        if not server or server == "composio":
            continue
        counts[str(server)] = counts.get(str(server), 0) + 1

    groups: list[BigTool] = []
    for server, count in sorted(counts.items()):
        override = resolve_tool_override(f"mcp_{server}_tool", overrides)
        description = str(override.get("description") or f"{server} MCP 服务器")
        when = str(override.get("when_to_use") or "").strip()
        if when:
            description = f"{description} {when}"
        groups.append(
            BigTool(
                key=f"mcp:{server}",
                title=server,
                description=description[:260],
                tool_count=count,
                kind="mcp",
            )
        )

    if include_composio:
        for item in load_composio_toolkits():
            slug = str(item.get("slug") or "").strip()
            if not slug:
                continue
            count = item.get("tools_count")
            try:
                tool_count = int(count) if count is not None else None
            except (TypeError, ValueError):
                tool_count = None
            description = " ".join(str(item.get("description") or "").split())
            groups.append(
                BigTool(
                    key=f"composio:{slug}",
                    title=str(item.get("name") or slug),
                    description=description[:200],
                    tool_count=tool_count,
                    kind="composio",
                )
            )
    return groups


def render_catalog(groups: list[BigTool]) -> str:
    """把大工具目录渲染成模型可读的紧凑文本。"""

    if not groups:
        return ""
    lines = [
        "以下是全部可用的大工具（一级目录）。先根据用户需求选择少数相关项，"
        "再调用 inari_select_tools 异步获取这些小工具清单；拿到清单后用 "
        "inari_call_tool 调用具体小工具。不要凭空编造大工具 ID 或小工具参数。"
    ]
    for group in groups:
        count = f"（{group.tool_count} 个小工具）" if group.tool_count is not None else ""
        lines.append(f"- {group.key} | {group.title} | {group.description}{count}")
    return "\n".join(lines)
