#!/usr/bin/env python3
# Inari · 长期记忆写回策略测试
# 文件：system/tests/unit/test_memory_write_policy.py
# 版本：随 Inari 仓库统一管理
# 依赖：core.memory_policy, unittest, uuid
# 联动：无直接导入方
# 层级：Test — 单元测试
"""长期记忆写回纯策略测试。"""

from __future__ import annotations

import unittest
from uuid import uuid4

from core.memory_policy import (
    ExistingMemoryAction,
    candidate_subject_user_id,
    decide_existing_memory,
    stored_subject_user_id,
    supersession_targets,
)


class MemoryWritePolicyTest(unittest.TestCase):
    def test_candidate_scope_and_storage_ownership(self) -> None:
        self.assertEqual(candidate_subject_user_id("group", "42"), "42")
        self.assertIsNone(candidate_subject_user_id("private", "42"))
        self.assertIsNone(
            stored_subject_user_id("group", "42", shared=True)
        )
        self.assertEqual(
            stored_subject_user_id("group", "42", shared=False), "42"
        )
        self.assertEqual(
            stored_subject_user_id("private", "42", shared=True), "42"
        )

    def test_existing_memory_action_matrix(self) -> None:
        self.assertEqual(
            decide_existing_memory(
                explicit=True,
                has_new_embedding=True,
                existing_embedding_dim=None,
            ),
            ExistingMemoryAction(boost=True, update_embedding=True),
        )
        self.assertEqual(
            decide_existing_memory(
                explicit=False,
                has_new_embedding=True,
                existing_embedding_dim=1024,
            ),
            ExistingMemoryAction(boost=False, update_embedding=False),
        )
        self.assertEqual(
            decide_existing_memory(
                explicit=False,
                has_new_embedding=False,
                existing_embedding_dim=None,
            ),
            ExistingMemoryAction(boost=False, update_embedding=False),
        )

    def test_supersession_excludes_target_and_deduplicates(self) -> None:
        target = uuid4()
        old = uuid4()
        another = uuid4()
        self.assertEqual(
            supersession_targets([old, target, old, another], target),
            (old, another),
        )


if __name__ == "__main__":
    unittest.main()
