#!/usr/bin/env python3
# Inari · test_tool_metadata
# 文件：system/tests/unit/test_tool_metadata.py
# 版本：随 Inari 仓库统一管理
# 依赖：ports.tools, units.ToolUnit.metadata, unittest
# 联动：无直接导入方
# 层级：Test — 单元/集成测试

"""测试模块：system/tests/unit/test_tool_metadata.py。"""
from __future__ import annotations

import unittest

from ports.tools import ToolExample, ToolManifest
from units.ToolUnit.metadata import (
    apply_tool_override,
    format_tool_description,
    metadata_warnings,
    resolve_tool_override,
)


# ============================================================================
# 1. 主要实现
# ============================================================================
class ToolMetadataTest(unittest.TestCase):
    """ToolMetadataTest：测试用例集合。"""
    def test_format_structured_description(self) -> None:
        """测试用例：test_format_structured_description。"""
        manifest = ToolManifest(
            name="demo",
            description="查询演示数据。",
            parameters={
                "type": "object",
                "properties": {"q": {"type": "string", "description": "查询词"}},
                "required": ["q"],
            },
            category="search",
            tags=("demo", "查询"),
            when_to_use="用户需要查询演示数据时。",
            when_not_to_use="用户询问时间时。",
            returns="演示结果列表。",
            examples=(ToolExample("查询演示", {"q": "demo"}),),
        )
        text = format_tool_description(manifest)
        for phrase in ("用途：查询演示数据。", "类别：检索", "标签：demo、查询", "适用场景：", "不适用场景：", "参数说明：", "返回：", "示例："):
            self.assertIn(phrase, text)

    def test_schema_and_metadata_warnings(self) -> None:
        """测试用例：test_schema_and_metadata_warnings。"""
        manifest = ToolManifest(
            name="broken",
            description="",
            parameters={"type": "not-a-valid-type"},
        )
        warnings = metadata_warnings(manifest)
        self.assertIn("missing_description", warnings)
        self.assertIn("missing_when_to_use", warnings)
        self.assertTrue(any(w.startswith("invalid_parameters_schema") for w in warnings))


    def test_parameter_schema_override_repairs_missing_description(self) -> None:
        """测试用例：参数 schema 覆盖可补回缺失描述与类型。"""
        manifest = ToolManifest(
            name="mcp_composio_composio_multi_execute_tool",
            description="执行多个 Composio 工具。",
            parameters={
                "type": "object",
                "properties": {
                    "tools": {"type": "array", "description": "工具列表"},
                    "sync_response_to_workbench": {"not": {}},
                },
                "required": ["tools", "sync_response_to_workbench"],
            },
            when_to_use="用户确认后执行工具时。",
            returns="工具执行结果。",
        )
        self.assertIn(
            "missing_parameter_description:sync_response_to_workbench",
            metadata_warnings(manifest),
        )
        updated = apply_tool_override(
            manifest,
            {
                "parameter_schemas": {
                    "sync_response_to_workbench": {
                        "type": "boolean",
                        "description": "是否把完整结果同步到 workbench。",
                    }
                }
            },
        )
        schema = updated.parameters["properties"]["sync_response_to_workbench"]
        self.assertEqual(schema["type"], "boolean")
        self.assertEqual(schema["description"], "是否把完整结果同步到 workbench。")
        self.assertNotIn("missing_parameter_description:sync_response_to_workbench", metadata_warnings(updated))

    def test_exact_override_wins_over_wildcard(self) -> None:
        """测试用例：test_exact_override_wins_over_wildcard。"""
        overrides = {
            "mcp_finance_*": {"category": "finance", "tags": ["金融"], "description": "通配符描述"},
            "mcp_finance_company": {"category": "finance", "description": "精确描述"},
        }
        merged = resolve_tool_override("mcp_finance_company", overrides)
        self.assertEqual(merged["description"], "精确描述")
        self.assertEqual(merged["tags"], ["金融"])


if __name__ == "__main__":
    unittest.main()
