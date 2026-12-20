#!/usr/bin/env python3
# Inari · 组合根：构建与机器人框架无关的应用运行时
# 文件：system/composition/bootstrap.py
# 版本：随 Inari 仓库统一管理
# 依赖：composition.runtime, shared.*, units.*
# 联动：被 AstrBot 插件导入
# 层级：Composition Root
"""组合根：唯一负责把端口实现接到驱动适配器上的位置。

当前接入层为 AstrBot 插件（integrations/astrbot_plugin_inari），本模块不导入
任何机器人框架。
"""

from __future__ import annotations

from dataclasses import dataclass
import logging

from composition.runtime import InariRuntime
from ports.messaging import Messaging
from shared.admin_settings import AdminSettings
from shared.chat_settings import ChatRuntimeSettings
from shared.db_settings import PostgresSettings
from shared.embedding_settings import EmbeddingSettings
from shared.graph_settings import GraphSettings
from shared.interaction_settings import InteractionSettings
from shared.llm_settings import DeepSeekSettings
from shared.mcp_settings import McpSettings
from shared.neo4j_settings import Neo4jSettings
from shared.observability import configure_event_logging, configure_framework_logging
from shared.memory_settings import MemorySettings
from shared.persona import PersonaSettings, compose_system_prompt, load_persona
from shared.prompts import load_prompt
from shared.settings import M0Settings
from shared.tool_settings import ToolSettings
from units.ChatUnit.service import PlaceholderChatService
from units.SchedulerUnit.service import ChatScheduler
from verticals.ChatModule.service import ChatModule

logger = logging.getLogger("inari.bootstrap")


@dataclass
class InariApplication:
    """可启动/停止的 Inari 应用实例。"""

    settings: M0Settings
    runtime: InariRuntime
    chat_scenario: ChatModule
    scheduler: ChatScheduler

    async def start(self) -> None:
        await self.runtime.start()

    async def stop(self) -> None:
        await self.scheduler.close()
        await self.runtime.stop()


def build_application(*, messenger: Messaging | None = None) -> InariApplication:
    """构建 Inari 运行时；消息接入与主动发送由调用方注入。"""

    configure_event_logging()
    configure_framework_logging()

    settings = M0Settings.from_env()
    persona_settings = PersonaSettings.from_env()
    persona = (
        load_persona(
            persona_settings.persona_id,
            max_chars=persona_settings.max_chars,
        )
        if persona_settings.persona_id
        else None
    )
    chat_system_prompt = compose_system_prompt(
        load_prompt("chat_system.txt"), persona
    )
    if persona is not None:
        logger.info(
            "Persona loaded: %s (%s) prompt_chars=%d",
            persona.persona_id,
            persona.full_name or persona.code_name,
            len(persona.prompt),
        )

    placeholder = PlaceholderChatService(settings.chat_reply)
    interaction = InteractionSettings.from_env()
    runtime = InariRuntime(
        placeholder=placeholder,
        deepseek_settings=DeepSeekSettings.from_env(),
        embedding_settings=EmbeddingSettings.from_env(),
        postgres_settings=PostgresSettings.from_env(),
        neo4j_settings=Neo4jSettings.from_env(),
        graph_settings=GraphSettings.from_env(),
        tool_settings=ToolSettings.from_env(),
        mcp_settings=McpSettings.from_env(),
        admin_settings=AdminSettings.from_env(),
        memory_settings=MemorySettings.from_env(),
        chat_settings=ChatRuntimeSettings.from_env(),
        chat_system_prompt=chat_system_prompt,
        extraction_prompt=load_prompt("memory_extract.txt"),
        rewrite_prompt=load_prompt("query_rewrite.txt"),
        summary_prompt=load_prompt("summary_update.txt"),
        graph_prompt=load_prompt("graph_extract.txt"),
        messenger=messenger,
    )
    scheduler = ChatScheduler(
        debounce_seconds=interaction.debounce_seconds,
        cooldown_seconds=interaction.cooldown_seconds,
        group_serialize=interaction.group_serialize,
    )
    return InariApplication(
        settings=settings,
        runtime=runtime,
        chat_scenario=ChatModule(responder=runtime, scheduler=scheduler),
        scheduler=scheduler,
    )
