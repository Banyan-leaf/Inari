#!/usr/bin/env python3
# Inari · test_tool_router
# 文件：system/tests/unit/test_tool_router.py
# 版本：随 Inari 仓库统一管理
# 依赖：ports.memory, ports.tools, shared.tool_settings, units.ToolUnit.manager, units.ToolUnit.router, unittest
# 联动：无直接导入方
# 层级：Test — 单元/集成测试

"""测试模块：system/tests/unit/test_tool_router.py。"""
from __future__ import annotations

import unittest

from ports.memory import MemoryScope
from ports.tools import ToolContext, ToolManifest, ToolResult
from shared.tool_settings import ToolSettings
from units.ToolUnit.manager import McpManager
from units.ToolUnit.router import ToolRouter


# ============================================================================
# 1. 主要实现
# ============================================================================
def manifest(name: str, *, category="general", tags=(), description="", when=""):
    """manifest：实现test_tool_router对应逻辑。

    Args:
        name: 名称。（str）
        category: 参数。
        tags: 参数。
        description: 参数。
        when: 参数。
    """
    return ToolManifest(
        name=name,
        description=description or name,
        parameters={"type": "object", "properties": {}},
        category=category,
        tags=tuple(tags),
        when_to_use=when,
    )


class _RoutingTool:
    """_RoutingTool：test_tool_router。"""
    source = "builtin"

    def __init__(self, manifest: ToolManifest) -> None:
        """初始化实例。"""
        self.manifest = manifest

    async def execute(self, arguments, context: ToolContext) -> ToolResult:
        """execute：实现test_tool_router对应逻辑。

        Args:
            arguments: 参数对象。
            context: 调用上下文。（ToolContext）

        Returns:
            ToolResult。
        """
        return ToolResult(True, "ok")


class ToolManagerRoutingTest(unittest.TestCase):
    """ToolManagerRoutingTest：测试用例集合。"""
    def test_manager_routes_only_when_inventory_is_large(self) -> None:
        """测试用例：test_manager_routes_only_when_inventory_is_large。"""
        settings = ToolSettings(router_enabled=True, router_limit=2, router_min_tools=2)
        manager = McpManager(store=None, settings=settings)
        for item in [
            manifest("get_current_time", category="time", tags=("现在几点", "时间")),
            manifest("echo_text", category="diagnostics", tags=("回显",)),
            manifest("mcp_secedgar_search", category="finance", tags=("公司", "SEC")),
            manifest("mcp_context7_query", category="documentation", tags=("文档",)),
            manifest("mcp_composio_exec", category="integration", tags=("第三方",)),
        ]:
            manager.register(_RoutingTool(item))
        all_specs = manager.list_tool_specs(
            scope=MemoryScope("private", "1"), is_admin=True

        )
        self.assertEqual(len(all_specs), 5)
        routed = manager.list_tool_specs(
            scope=MemoryScope("private", "1"),
            is_admin=True,
            query="现在几点了？",
        )
        self.assertLessEqual(len(routed), 2)
        self.assertIn("get_current_time", [spec.name for spec in routed])
        self.assertIn("用途：", routed[0].description)
        inventory = manager.tool_inventory()
        self.assertTrue(all(item["parameters_schema"] for item in inventory))
        self.assertTrue(all(item["category"] for item in inventory))


class ToolRouterTest(unittest.TestCase):
    """ToolRouterTest：测试用例集合。"""
    def _manifests(self):
        """_manifests：test_tool_router的内部辅助操作。"""
        items = [
            manifest("get_current_time", category="time", tags=("现在几点", "时间", "北京时间"), when="用户询问当前时间时使用。"),
            manifest("echo_text", category="diagnostics", tags=("回显", "测试")),
            manifest("count_my_memories", category="memory", tags=("记忆", "数量")),
        ]
        for index in range(5):
            items.append(manifest(f"mcp_secedgar_company_{index}", category="finance", tags=("公司", "SEC", "年报", "财报"), when="查询公司公告和财务数据。"))
        for index in range(5):
            items.append(manifest(f"mcp_context7_docs_{index}", category="documentation", tags=("文档", "FastAPI", "API", "库"), when="查询软件库文档。"))
        for index in range(4):
            items.append(manifest(f"mcp_composio_tool_{index}", category="integration", tags=("第三方", "应用", "邮件"), when="使用第三方应用。"))
        return items

    def test_selects_relevant_tools_with_limit(self) -> None:
        """测试用例：test_selects_relevant_tools_with_limit。"""
        router = ToolRouter(limit=5, min_tools=5)
        items = self._manifests()
        time_route = router.select("现在几点了？", items)
        self.assertIn("get_current_time", time_route.selected)
        self.assertLessEqual(len(time_route.selected), 5)

        finance_route = router.select("帮我查一下苹果公司年报和 SEC 公告", items)
        self.assertTrue(any(name.startswith("mcp_secedgar") for name in finance_route.selected))

        docs_route = router.select("FastAPI 文档里怎么配置依赖注入", items)
        self.assertTrue(any(name.startswith("mcp_context7") for name in docs_route.selected))

    def test_small_inventory_returns_all(self) -> None:
        """测试用例：test_small_inventory_returns_all。"""
        router = ToolRouter(limit=5, min_tools=12)
        items = self._manifests()[:4]
        route = router.select("现在几点", items)
        self.assertEqual(set(route.selected), {item.name for item in items})


if __name__ == "__main__":
    unittest.main()
