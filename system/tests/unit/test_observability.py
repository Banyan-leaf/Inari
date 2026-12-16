#!/usr/bin/env python3
# Inari · test_observability
# 文件：system/tests/unit/test_observability.py
# 版本：随 Inari 仓库统一管理
# 依赖：json, pathlib, shared.observability, tempfile, unittest
# 联动：无直接导入方
# 层级：Test — 单元/集成测试

"""测试模块：system/tests/unit/test_observability.py。"""
from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

import shared.observability as observability


# ============================================================================
# 1. 主要实现
# ============================================================================
class ObservabilityTest(unittest.TestCase):
    """ObservabilityTest：测试用例集合。"""
    def test_emit_event_writes_json_and_redacts_secrets(self) -> None:
        """测试用例：test_emit_event_writes_json_and_redacts_secrets。"""
        with tempfile.TemporaryDirectory() as directory:
            previous = observability._configured
            handler_count = len(observability._event_logger.handlers)
            observability._configured = False
            try:
                output = Path(directory) / "events.jsonl"
                observability.configure_event_logging(str(output))
                observability.emit_event(
                    "test.event",
                    request_id="req-1",
                    tool="echo",
                    password="must-not-appear",
                    nested={"api_key": "hidden", "value": 1},
                    prompt_tokens=12,
                    total_tokens=34,
                )
                line = output.read_text(encoding="utf-8").strip().splitlines()[-1]
                payload = json.loads(line)
                self.assertEqual(payload["event"], "test.event")
                self.assertEqual(payload["request_id"], "req-1")
                self.assertEqual(payload["fields"]["tool"], "echo")
                self.assertEqual(payload["fields"]["password"], "<redacted>")
                self.assertEqual(payload["fields"]["nested"]["api_key"], "<redacted>")
                self.assertEqual(payload["fields"]["prompt_tokens"], 12)
                self.assertEqual(payload["fields"]["total_tokens"], 34)
                self.assertNotIn("must-not-appear", line)
            finally:
                for handler in list(observability._event_logger.handlers)[handler_count:]:
                    observability._event_logger.removeHandler(handler)
                    handler.close()
                observability._configured = previous


if __name__ == "__main__":
    unittest.main()
