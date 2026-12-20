#!/usr/bin/env python3
# Inari · 后台回合任务处理与重试编排
# 文件：system/units/ChatUnit/turn_job_processor.py
# 版本：随 Inari 仓库统一管理
# 依赖：asyncio, ports.memory, shared.chat_settings, units.ChatUnit.memory_writeback, units.ChatUnit.summary_update
# 联动：被 units.ChatUnit.service 导入
# 层级：L2 — 业务单元
"""后台回合任务处理与重试编排。"""

from __future__ import annotations

import asyncio
import logging

from ports.memory import TurnJob, TurnJobProcessingStore
from shared.chat_settings import ChatRuntimeSettings
from units.ChatUnit.memory_writeback import MemoryWritebackService
from units.ChatUnit.summary_update import SummaryUpdateService

logger = logging.getLogger(__name__)


class TurnJobProcessor:
    """领取持久化回合，执行摘要和记忆写回，并维护重试状态。"""

    def __init__(
        self,
        *,
        store: TurnJobProcessingStore,
        chat_settings: ChatRuntimeSettings,
        summary_update: SummaryUpdateService,
        memory_writeback: MemoryWritebackService,
    ) -> None:
        self._store = store
        self._chat_settings = chat_settings
        self._summary_update = summary_update
        self._memory_writeback = memory_writeback

    async def run_pending_jobs(self, limit: int = 10) -> int:
        """领取并处理最多 ``limit`` 个当前可运行任务。"""

        processed = 0
        for _ in range(max(0, limit)):
            job = await self._store.claim_turn_job()
            if job is None:
                break
            processed += 1
            try:
                await self._process(job)
            except Exception as exc:  # noqa: BLE001 - record and retry later
                logger.warning(
                    "turn job %d failed (%s) attempts=%d/%d",
                    job.id,
                    type(exc).__name__,
                    job.attempts + 1,
                    job.max_attempts,
                )
                base = self._chat_settings.extraction_retry_base_seconds
                delay = min(base * (2**job.attempts), 600) if base > 0 else 0
                try:
                    await self._store.fail_turn_job(
                        job.id, type(exc).__name__, delay
                    )
                except Exception as mark_exc:  # noqa: BLE001
                    logger.warning(
                        "turn job failure record failed: %s",
                        type(mark_exc).__name__,
                    )
            else:
                try:
                    await self._store.mark_turn_job_done(job.id)
                except Exception as mark_exc:  # noqa: BLE001
                    logger.warning(
                        "turn job done mark failed: %s", type(mark_exc).__name__
                    )
        return processed

    async def _process(self, job: TurnJob) -> None:
        messages = await self._store.get_messages_by_ids(
            job.scope, [job.user_message_id, job.assistant_message_id]
        )
        by_id = {message.id: message for message in messages}
        user_message = by_id.get(job.user_message_id)
        assistant_message = by_id.get(job.assistant_message_id)
        if user_message is None or assistant_message is None:
            raise RuntimeError("turn messages missing")

        try:
            await self._summary_update.update(job.scope, job.request_id)
        except Exception as exc:  # noqa: BLE001 - summary is best effort
            logger.warning("summary update failed: %s", type(exc).__name__)
        if self._chat_settings.extraction_enabled:
            await self._memory_writeback.write(job, user_message, assistant_message)

    async def wait_until_idle(self, timeout: float | None = None) -> int:
        """持续领取任务，直到队列暂时为空。"""

        async def _drain() -> int:
            total = 0
            while True:
                processed = await self.run_pending_jobs(limit=20)
                total += processed
                if processed == 0:
                    return total

        if timeout is None:
            return await _drain()
        return await asyncio.wait_for(_drain(), timeout)
