#!/usr/bin/env python3
# Inari · test_style_guard
# 文件：system/tests/unit/test_style_guard.py
# 版本：随 Inari 仓库统一管理
# 依赖：core.dialog.style_guard, unittest
# 联动：无直接导入方
# 层级：Test — 单元/集成测试

"""测试模块：system/tests/unit/test_style_guard.py。"""
from __future__ import annotations

import unittest

from core.dialog.style_guard import StyleGuard


# ============================================================================
# 1. 主要实现
# ============================================================================
class StyleGuardTest(unittest.TestCase):
    """StyleGuardTest：测试用例集合。"""
    def setUp(self) -> None:
        """setUp：实现test_style_guard对应逻辑。

        Returns:
            None。
        """
        self.guard = StyleGuard()

    def test_removes_trailing_follow_up_question(self) -> None:
        """测试用例：test_removes_trailing_follow_up_question。"""
        result = self.guard.clean("答案在这里。\n\n需要我继续展开吗？")
        self.assertEqual(result.text, "答案在这里。")
        self.assertIn("trailing_follow_up", result.flags)
        self.assertTrue(result.changed)
        self.assertFalse(result.needs_rewrite)

    def test_removes_generic_ending(self) -> None:
        """测试用例：test_removes_generic_ending。"""
        result = self.guard.clean("答案在这里。\n\n希望对你有帮助。")
        self.assertEqual(result.text, "答案在这里。")
        self.assertIn("generic_ending", result.flags)

    def test_preserves_question_when_it_is_the_only_content(self) -> None:
        """测试用例：test_preserves_question_when_it_is_the_only_content。"""
        result = self.guard.clean("你想查哪一个库？")
        self.assertEqual(result.text, "你想查哪一个库？")
        self.assertFalse(result.changed)

    def test_detects_contrast_and_marks_rewrite_needed(self) -> None:
        """测试用例：test_detects_contrast_and_marks_rewrite_needed。"""
        result = self.guard.clean("这不是工具的问题，而是权限的问题。")
        self.assertIn("contrast_pattern", result.flags)
        self.assertTrue(result.needs_rewrite)
        self.assertEqual(result.text, "这不是工具的问题，而是权限的问题。")

    def test_removes_leading_filler(self) -> None:
        """测试用例：test_removes_leading_filler。"""
        result = self.guard.clean("值得一提的是，答案在文档里。")
        self.assertEqual(result.text, "答案在文档里。")
        self.assertIn("filler_phrase", result.flags)
        self.assertTrue(result.changed)


if __name__ == "__main__":
    unittest.main()
