from __future__ import annotations

import json
import os
import unittest
from unittest.mock import patch

from shared.mcp_settings import McpSettings


class McpSettingsTest(unittest.TestCase):
    def test_from_env_json_and_secret_hidden_from_repr(self) -> None:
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
