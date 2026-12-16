#!/usr/bin/env python3
# Inari · test_persona
# 文件：system/tests/unit/test_persona.py
# 版本：随 Inari 仓库统一管理
# 依赖：json, os, pathlib, shared.persona, tempfile, unittest, unittest.mock
# 联动：无直接导入方
# 层级：Test — 单元/集成测试

"""测试模块：system/tests/unit/test_persona.py。"""
from __future__ import annotations

import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from shared.persona import (
    PersonaProfile,
    PersonaSettings,
    compose_system_prompt,
    load_persona,
    render_persona_prompt,
)


# ============================================================================
# 1. 主要实现
# ============================================================================
class PersonaTest(unittest.TestCase):
    """PersonaTest：测试用例集合。"""
    def test_load_soc_a002(self) -> None:
        """测试用例：test_load_soc_a002。"""
        persona = load_persona("SOC-A002")
        self.assertEqual(persona.persona_id, "SOC-A002")
        self.assertEqual(persona.code_name, "稻荷")
        self.assertEqual(persona.full_name, "白麗月汐")
        self.assertLessEqual(len(persona.prompt), 10000)
        self.assertFalse(persona.prompt.endswith("…"))
        for phrase in ("白麗月汐", "狐耳", "边际效益", "礼制", "虚拟角色", "角色扮演"):
            self.assertIn(phrase, persona.prompt)
        for phrase in ("时间银行", "理事会", "黎明系统", "场景动作参考", "（狐耳"):
            self.assertNotIn(phrase, persona.prompt)

    def test_reject_invalid_persona_id(self) -> None:
        """测试用例：test_reject_invalid_persona_id。"""
        for persona_id in ("../SOC-A002", "a/b", "a b", ""):
            with self.assertRaises(ValueError):
                load_persona(persona_id)

    def test_render_truncates_to_budget(self) -> None:
        """测试用例：test_render_truncates_to_budget。"""
        data = json.loads(
            Path("system/config/personas/SOC-A002.json").read_text(encoding="utf-8")
        )
        prompt = render_persona_prompt(data, max_chars=800)
        self.assertLessEqual(len(prompt), 800)
        self.assertTrue(prompt.endswith("…"))

    def test_compose_system_prompt(self) -> None:
        """测试用例：test_compose_system_prompt。"""
        base = "运行规则"
        persona = PersonaProfile(
            persona_id="X",
            code_name="稻荷",
            full_name="白麗月汐",
            prompt="【角色设定】测试",
        )
        composed = compose_system_prompt(base, persona)
        self.assertTrue(composed.startswith("运行规则"))
        self.assertIn("【角色设定】测试", composed)
        self.assertEqual(compose_system_prompt(base, None), "运行规则")

    def test_persona_settings_from_env(self) -> None:
        """测试用例：test_persona_settings_from_env。"""
        with patch.dict(
            os.environ,
            {"PERSONA_ID": "SOC-A002", "PERSONA_MAX_CHARS": "9000"},
            clear=False,
        ):
            settings = PersonaSettings.from_env()
        self.assertEqual(settings.persona_id, "SOC-A002")
        self.assertEqual(settings.max_chars, 9000)

        with patch.dict(os.environ, {"PERSONA_ID": "", "PERSONA_MAX_CHARS": ""}, clear=False):
            settings = PersonaSettings.from_env()
        self.assertIsNone(settings.persona_id)
        self.assertEqual(settings.max_chars, 10000)


if __name__ == "__main__":
    unittest.main()
