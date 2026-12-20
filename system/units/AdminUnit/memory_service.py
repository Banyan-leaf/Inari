#!/usr/bin/env python3
# Inari · 管理台记忆与身份维护用例
# 文件：system/units/AdminUnit/memory_service.py
# 版本：随 Inari 仓库统一管理
# 依赖：ports.admin_repository, ports.audit, ports.embedding, ports.graph, ports.memory, shared.embedding_settings, shared.graph_settings, uuid
# 联动：被 units.AdminUnit.service 导入
# 层级：L2 — 业务单元
"""管理台记忆、别名、向量重建与图谱重排用例。"""

from __future__ import annotations

import logging
from uuid import UUID

from ports.admin_repository import AdminMemoryQueryRepository, JsonObject
from ports.audit import AuditPort
from ports.embedding import EmbeddingProvider
from ports.graph import GraphMaintenanceRepository
from ports.memory import MemoryMaintenanceRepository, MemoryScope
from shared.embedding_settings import EmbeddingSettings
from shared.graph_settings import GraphSettings

logger = logging.getLogger(__name__)


class MemoryAdminService:
    """管理台记忆、身份别名和向量维护用例。"""

    def __init__(
        self,
        *,
        memory_store: MemoryMaintenanceRepository | None,
        admin_repository: AdminMemoryQueryRepository | None,
        graph_repository: GraphMaintenanceRepository | None,
        graph_enabled: bool,
        graph_settings: GraphSettings,
        embedding_provider: EmbeddingProvider | None,
        embedding_settings: EmbeddingSettings | None,
        audit_service: AuditPort,
    ) -> None:
        self._memory_store = memory_store
        self._admin_repository = admin_repository
        self._graph_repository = graph_repository
        self._graph_enabled = graph_enabled
        self._graph_settings = graph_settings
        self._embedding_provider = embedding_provider
        self._embedding_settings = embedding_settings
        self._audit_service = audit_service

    def _store(self) -> MemoryMaintenanceRepository:
        if self._memory_store is None:
            raise RuntimeError("memory store unavailable")
        return self._memory_store

    def _repo(self) -> AdminMemoryQueryRepository:
        if self._admin_repository is None:
            raise RuntimeError("admin repository unavailable")
        return self._admin_repository

    async def list_memories(
        self,
        *,
        scope: str | None = None,
        subject_user_id: str | None = None,
        include_inactive: bool = False,
        limit: int = 100,
    ) -> list[JsonObject]:
        scope_type = scope_id = None
        if scope:
            parsed = MemoryScope.parse(scope)
            scope_type, scope_id = parsed.type, parsed.id
        return await self._repo().list_memories(
            scope_type=scope_type,
            scope_id=scope_id,
            subject_user_id=subject_user_id,
            include_inactive=include_inactive,
            limit=limit,
        )

    async def update_memory(
        self,
        *,
        scope: str,
        memory_id: str,
        content: str,
        actor: str = "web-admin",
    ) -> JsonObject:
        store = self._store()
        parsed_scope = MemoryScope.parse(scope)
        normalized_id = UUID(memory_id)
        clean = " ".join(str(content).split()).strip()
        if not clean:
            raise ValueError("content is required")
        if await store.get_memory(parsed_scope, normalized_id) is None:
            raise ValueError("memory not found")
        embedding: list[float] | None = None
        model: str | None = None
        if self._embedding_provider is not None:
            vectors = await self._embedding_provider.embed([clean])
            if not vectors:
                raise RuntimeError("embedding failed")
            embedding = vectors[0]
            model = self._embedding_provider.model
        record = await store.update_memory_content(
            parsed_scope,
            normalized_id,
            clean,
            embedding=embedding,
            embedding_model=model,
            metadata_patch={"corrected": True, "corrected_by": actor},
        )
        if record is None:
            raise RuntimeError("memory update failed")
        graph_requeued = False
        if self._graph_enabled and self._graph_repository is not None:
            try:
                graph_requeued = await self._graph_repository.reset_memory_graph(
                    parsed_scope,
                    normalized_id,
                    max_attempts=self._graph_settings.extract_max_attempts,
                )
            except Exception:  # noqa: BLE001 - memory correction remains committed
                logger.exception("admin memory graph requeue failed")
        detail = {
            "updated": True,
            "embedding_updated": embedding is not None,
            "graph_requeued": graph_requeued,
        }
        await self._audit_service.record_admin(
            actor=actor,
            action="memory_update",
            target=f"{scope}:{memory_id}",
            status="ok",
            detail=detail,
        )
        return detail

    async def list_aliases(
        self,
        *,
        subject_user_id: str | None = None,
        q: str | None = None,
        limit: int = 100,
    ) -> list[JsonObject]:
        rows = await self._store().list_user_aliases(
            subject_user_id=subject_user_id,
            q=q,
            limit=limit,
        )
        return [self._serialize_alias(row) for row in rows]

    async def save_alias(
        self,
        *,
        alias: str,
        subject_user_id: str,
        actor: str = "web-admin",
    ) -> JsonObject:
        row = await self._store().upsert_user_alias(
            alias=alias,
            subject_user_id=subject_user_id,
            source="manual",
        )
        result = self._serialize_alias(row)
        await self._audit_service.record_admin(
            actor=actor,
            action="alias_save",
            target=f"{subject_user_id}:{alias}",
            status="ok",
            detail={"subject_user_id": subject_user_id, "alias": alias},
        )
        return result

    async def delete_alias(
        self,
        *,
        alias: str,
        subject_user_id: str,
        actor: str = "web-admin",
    ) -> JsonObject:
        deleted = await self._store().deactivate_user_alias(
            alias=alias,
            subject_user_id=subject_user_id,
        )
        await self._audit_service.record_admin(
            actor=actor,
            action="alias_delete",
            target=f"{subject_user_id}:{alias}",
            status="ok" if deleted else "not_found",
            detail={"deleted": deleted},
        )
        return {"deleted": deleted}

    async def deactivate_memory(
        self,
        *,
        scope: str,
        memory_id: str,
        actor: str = "web-admin",
    ) -> JsonObject:
        deactivated = await self._store().deactivate_memory(
            MemoryScope.parse(scope), UUID(memory_id)
        )
        await self._audit_service.record_admin(
            actor=actor,
            action="memory_deactivate",
            target=f"{scope}:{memory_id}",
            status="ok" if deactivated else "not_found",
            detail={"deactivated": deactivated},
        )
        return {"deactivated": deactivated}

    async def reindex_embeddings(
        self,
        *,
        scope: str | None = None,
        force: bool = False,
        dry_run: bool = False,
        limit: int = 50,
        actor: str = "web-admin",
    ) -> JsonObject:
        provider = self._embedding_provider
        if not dry_run and provider is None:
            raise RuntimeError("embedding provider unavailable")
        normalized_limit = max(1, min(500, int(limit)))
        parsed_scope = MemoryScope.parse(scope) if scope else None
        if not force and self._embedding_settings is None:
            raise RuntimeError("embedding settings unavailable")
        rows = await self._store().list_embedding_reindex_candidates(
            scope=parsed_scope,
            embedding_model=(
                self._embedding_settings.model
                if self._embedding_settings is not None
                else None
            ),
            embedding_dimension=(
                self._embedding_settings.dimension
                if self._embedding_settings is not None
                else None
            ),
            force=force,
            limit=normalized_limit,
        )
        if dry_run:
            result: JsonObject = {
                "scanned": len(rows),
                "updated": 0,
                "dry_run": True,
            }
        else:
            assert provider is not None and self._embedding_settings is not None
            vectors = await provider.embed([row.content for row in rows])
            if len(vectors) != len(rows):
                raise RuntimeError("embedding count mismatch")
            updated = 0
            for row, vector in zip(rows, vectors):
                if await self._store().update_memory_embedding(
                    row.scope, row.id, vector, provider.model
                ):
                    updated += 1
            result = {
                "scanned": len(rows),
                "updated": updated,
                "dry_run": False,
            }
        await self._audit_service.record_admin(
            actor=actor,
            action="memory_reindex",
            target=scope or "all",
            status="ok",
            detail=result,
        )
        return result

    @staticmethod
    def _serialize_alias(row: JsonObject) -> JsonObject:
        result = dict(row)
        for key in ("created_at", "updated_at"):
            value = result.get(key)
            isoformat = getattr(value, "isoformat", None)
            if callable(isoformat):
                result[key] = isoformat()
        return result
