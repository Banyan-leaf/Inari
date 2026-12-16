#!/usr/bin/env python3
# Inari · test_mcp_settings
# 文件：system/tests/unit/test_mcp_settings.py
# 版本：随 Inari 仓库统一管理
# 依赖：json, os, shared.mcp_settings, unittest, unittest.mock
# 联动：无直接导入方
# 层级：Test — 单元/集成测试

"""测试模块：system/tests/unit/test_mcp_settings.py。"""
from __future__ import annotations

import json
import os
import unittest
from unittest.mock import patch

from shared.mcp_settings import McpSettings


# ============================================================================
# 1. 主要实现
# ============================================================================
class McpSettingsTest(unittest.TestCase):
    """McpSettingsTest：测试用例集合。"""
    def test_from_env_json_and_secret_hidden_from_repr(self) -> None:
        """测试用例：test_from_env_json_and_secret_hidden_from_repr。"""
        raw = json.dumps(
            [
                {
                    "name": "mock",
                    "transport": "stdio",
                    "command": ["python", "-u", "server.py"],
                    "headers": {"Authorization": "Bearer secret"},
                }
            ]
        )
        with patch.dict(
            os.environ,
            {"MCP_ENABLED": "true", "MCP_SERVERS_JSON": raw},
            clear=False,
        ):
            settings = McpSettings.from_env()
        self.assertTrue(settings.enabled)
        self.assertEqual(len(settings.servers), 1)
        self.assertEqual(settings.servers[0].transport, "stdio")
        self.assertNotIn("secret", repr(settings))


if __name__ == "__main__":
    unittest.main()
