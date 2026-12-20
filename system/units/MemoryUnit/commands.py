#!/usr/bin/env python3
# Inari · 用户可读的记忆管理命令实现
# 文件：system/units/MemoryUnit/commands.py
# 版本：随 Inari 仓库统一管理
# 依赖：logging, ports.memory, ports.memory_admin
# 联动：被 composition.runtime, tests.integration.test_memory_admin 导入
# 层级：L2 — 业务单元
"""用户可读的记忆管理命令实现。"""

from __future__ import annotations

import logging
from typing import Any

from ports.audit import AuditPort
from ports.embedding import EmbeddingProvider
from ports.graph import GraphMaintenancePort
from ports.memory import MemoryCommandRepository, MemoryScope
from ports.memory_admin import MemoryCommandRequest

logger = logging.getLogger(__name__)


# ============================================================================
# 1. 主要实现
# ============================================================================
class MemoryCommandService:
    """MemoryCommandService：用户可读的记忆管理命令实现。"""
    def __init__(
        self,
        store: MemoryCommandRepository,
        *,
        embedding_provider: EmbeddingProvider | None = None,
        graph_service: GraphMaintenancePort | None = None,
        audit_service: AuditPort | None = None,
    ) -> None:
        self._store = store
        self._embedding_provider = embedding_provider
        self._graph_service = graph_service
        self._audit_service = audit_service

    @staticmethod
    def _target(request: MemoryCommandRequest) -> tuple[MemoryScope, str | None]:
        scope = MemoryScope.parse(request.scope)
        subject = request.user_id if scope.type == "group" else None
        return scope, subject

    async def _embed(self, text: str) -> tuple[list[float] | None, str | None]:
        if self._embedding_provider is None:
            return None, None
        try:
            vectors = await self._embedding_provider.embed([text])
            if vectors:
                return vectors[0], self._embedding_provider.model
        except Exception as exc:  # noqa: BLE001 - keyword fallback
            logger.warning("memory command embedding failed: %s", type(exc).__name__)
        return None, None

    async def _audit(
        self,
        request: MemoryCommandRequest,
        action: str,
        target: str,
        detail: dict[str, Any],
    ) -> None:
        if self._audit_service is None:
            return
        try:
            await self._audit_service.record_admin(
                actor=request.user_id,
                action=action,
                target=target,
                status="ok",
                detail=detail,
            )
        except Exception as exc:  # noqa: BLE001
            logger.warning("memory command audit failed: %s", type(exc).__name__)

    async def _memories(self, request: MemoryCommandRequest):
        scope, subject = self._target(request)
        records = await self._store.list_memories(
            scope, limit=200, subject_user_id=subject
        )
        return scope, records

    @staticmethod
    def _short(memory_id: object) -> str:
        return str(memory_id)[:8]

    async def show_memories(self, request: MemoryCommandRequest) -> str:
        _, memories = await self._memories(request)
        if not memories:
            return "当前没有关于你的长期记忆。"
        lines = [f"当前关于你的长期记忆（{len(memories)} 条）："]
        for index, memory in enumerate(memories, start=1):
            content = " ".join(memory.content.split())
            if len(content) > 90:
                content = content[:89].rstrip() + "…"
            lines.append(f"{index}. [{self._short(memory.id)}] [{memory.kind}] {content}")
        return "\n".join(lines)

    async def forget_me(self, request: MemoryCommandRequest) -> str:
        scope, subject = self._target(request)
        count = await self._store.forget_memories(scope, subject_user_id=subject)
        await self._audit(request, "memory_forget_all", request.scope, {"count": count})
        if count:
            return f"已忘掉 {count} 条关于你的长期记忆。"
        return "没有找到关于你的长期记忆。"

    async def forget_scope(self, request: MemoryCommandRequest) -> str:
        scope = MemoryScope.parse(request.scope)
        count = await self._store.forget_memories(scope, subject_user_id=None)
        await self._audit(request, "memory_forget_scope", request.scope, {"count": count})
        if count:
            return f"已清理当前会话的 {count} 条长期记忆。"
        return "当前会话没有可清理的长期记忆。"

    async def remember(self, request: MemoryCommandRequest, text: str) -> str:
        content = " ".join(str(text).split()).strip()
        if not content:
            return "用法：/remember <要记住的内容>"
        if len(content) > 240:
            content = content[:239].rstrip() + "…"
        scope, _ = self._target(request)
        existing = await self._store.find_exact_memory(
            scope, content, subject_user_id=request.user_id, include_shared=False
        )
        if existing is not None:
            return f"这条已经记着了（ID {self._short(existing.id)}）：{content}"
        embedding, model = await self._embed(content)
        record = await self._store.add_memory(
            scope=scope,
            content=content,
            kind="fact",
            subject_user_id=request.user_id,
            importance=0.8,
            confidence=0.95,
            embedding=embedding,
            embedding_model=model,
            metadata={
                "source": "command",
                "explicit": True,
                "remembered_by": request.user_id,
            },
        )
        if self._graph_service is not None:
            try:
                await self._graph_service.enqueue_memories(
                    scope=scope,
                    user_id=request.user_id,
                    memories=[record],
                    request_id=f"remember:{self._short(record.id)}",
                )
            except Exception as exc:  # noqa: BLE001
                logger.warning("remember graph enqueue failed: %s", type(exc).__name__)
        await self._audit(
            request,
            "memory_remember",
            f"{request.scope}:{record.id}",
            {"content_chars": len(content)},
        )
        return f"已记住（ID {self._short(record.id)}）：{content}"

    async def forget_matching(self, request: MemoryCommandRequest, query: str) -> str:
        needle = " ".join(str(query).split()).strip()
        if not needle:
            return "用法：/forget <记忆ID前8位或关键词>"
        scope, memories = await self._memories(request)
        lowered = needle.casefold()
        matches = [
            memory
            for memory in memories
            if str(memory.id).startswith(lowered)
            or lowered in memory.content.casefold()
        ]
        if not matches:
            return f"没有找到匹配「{needle}」的记忆。"
        for memory in matches:
            await self._store.deactivate_memory(scope, memory.id)
        await self._audit(
            request,
            "memory_forget",
            request.scope,
            {"query": needle, "memory_ids": [str(m.id) for m in matches]},
        )
        ids = "、".join(self._short(m.id) for m in matches)
        return f"已忘掉 {len(matches)} 条匹配的记忆（ID：{ids}）。"

    async def correct(
        self, request: MemoryCommandRequest, memory_ref: str, new_content: str
    ) -> str:
        ref = str(memory_ref).strip()
        content = " ".join(str(new_content).split()).strip()
        if not ref or not content:
            return "用法：/correct <记忆ID前8位> <新内容>"
        if len(content) > 240:
            content = content[:239].rstrip() + "…"
        scope, memories = await self._memories(request)
        matches = [memory for memory in memories if str(memory.id).startswith(ref.casefold())]
        if len(matches) != 1:
            if len(matches) == 0:
                return f"没有找到 ID 以「{ref}」开头的记忆，请先用 /memory 查看 ID。"
            return f"「{ref}」匹配到多条记忆，请提供更长的 ID 前缀。"
        target = matches[0]
        embedding, model = await self._embed(content)
        record = await self._store.update_memory_content(
            scope,
            target.id,
            content,
            embedding=embedding,
            embedding_model=model,
            metadata_patch={
                "corrected": True,
                "corrected_by": request.user_id,
            },
        )
        if record is None:
            return "更正失败：记忆不存在或已失效。"
        graph_note = ""
        if self._graph_service is not None:
            try:
                await self._graph_service.rebuild_memory(scope, target.id)
                graph_note = "，图谱已排队重建"
            except Exception as exc:  # noqa: BLE001
                logger.warning("correct graph rebuild failed: %s", type(exc).__name__)
                graph_note = "，图谱重建排队失败"
        await self._audit(
            request,
            "memory_correct",
            f"{request.scope}:{target.id}",
            {"old_content": target.content[:200], "new_content": content[:200]},
        )
        return f"已更正记忆 {self._short(target.id)}：{content}{graph_note}"
