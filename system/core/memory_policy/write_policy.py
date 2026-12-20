#!/usr/bin/env python3
# Inari · 长期记忆写回纯决策规则
# 文件：system/core/memory_policy/write_policy.py
# 版本：随 Inari 仓库统一管理
# 依赖：dataclasses, ports.memory, uuid
# 联动：被 units.ChatUnit.memory_writeback 导入
# 层级：L1 — 协议无关内核
"""长期记忆写回纯决策规则。"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from uuid import UUID

from ports.memory import ScopeType


@dataclass(frozen=True, slots=True)
class ExistingMemoryAction:
    """精确命中既有记忆时应执行的无副作用决策。"""

    boost: bool
    update_embedding: bool


def candidate_subject_user_id(scope_type: ScopeType, user_id: str) -> str | None:
    """群聊只比较当前主体的私有记忆；私聊沿用 scope 级检索。"""

    return user_id if scope_type == "group" else None


def stored_subject_user_id(
    scope_type: ScopeType,
    user_id: str,
    *,
    shared: bool,
) -> str | None:
    """群聊共享记忆无主体，其余记忆归属当前用户。"""

    if scope_type == "group" and shared:
        return None
    return user_id


def decide_existing_memory(
    *,
    explicit: bool,
    has_new_embedding: bool,
    existing_embedding_dim: int | None,
) -> ExistingMemoryAction:
    """决定精确复用时是否增强置信度以及补写向量。"""

    return ExistingMemoryAction(
        boost=explicit,
        update_embedding=has_new_embedding and existing_embedding_dim is None,
    )


def supersession_targets(
    candidates: Iterable[UUID],
    target_id: UUID,
) -> tuple[UUID, ...]:
    """排除自替代并稳定去重，保留模型给出的先后顺序。"""

    return tuple(
        dict.fromkeys(memory_id for memory_id in candidates if memory_id != target_id)
    )
