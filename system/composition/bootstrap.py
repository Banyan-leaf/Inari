#!/usr/bin/env python3
# Inari · 组合根：唯一负责把端口实现接到驱动适配器上的位置
# 文件：system/composition/bootstrap.py
# 版本：随 Inari 仓库统一管理
# 依赖：adapters.driving.http.admin, adapters.driving.http.health, adapters.driving.onebot.handlers, composition.runtime, nonebot, nonebot.adapters.onebot.v11, shared.admin_settings, shared.chat_settings 等
# 联动：被 start_clean 导入
# 层级：Composition Root
"""组合根：唯一负责把端口实现接到驱动适配器上的位置。"""

from __future__ import annotations

import nonebot
from nonebot.adapters.onebot.v11 import Adapter as OneBotV11Adapter

from adapters.driving.http.admin import register_admin_routes
from adapters.driving.http.health import register_health_route
from adapters.driving.onebot.handlers import register_onebot_handlers
from composition.runtime import InariRuntime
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


# ============================================================================
# 1. 主要实现
# ============================================================================
def build_application():
    """build_application：实现组合根：唯一负责把端口实现接到驱动适配器上的位置对应逻辑。"""
    nonebot.init()

    driver = nonebot.get_driver()
    configure_event_logging()
    configure_framework_logging()
    driver.register_adapter(OneBotV11Adapter)

    settings = M0Settings.from_nonebot()
    register_health_route(driver)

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
        nonebot.logger.info(
            "Persona loaded: {} ({}) prompt_chars={}",
            persona.persona_id,
            persona.full_name or persona.code_name,
            len(persona.prompt),
        )

    placeholder = PlaceholderChatService(settings.chat_reply)
    admin_settings = AdminSettings.from_env()
    runtime = InariRuntime(
        placeholder=placeholder,
        deepseek_settings=DeepSeekSettings.from_env(),
        embedding_settings=EmbeddingSettings.from_env(),
        postgres_settings=PostgresSettings.from_env(),
        neo4j_settings=Neo4jSettings.from_env(),
        graph_settings=GraphSettings.from_env(),
        tool_settings=ToolSettings.from_env(),
        mcp_settings=McpSettings.from_env(),
        admin_settings=admin_settings,
        memory_settings=MemorySettings.from_env(),
        chat_settings=ChatRuntimeSettings.from_env(),
        chat_system_prompt=chat_system_prompt,
        extraction_prompt=load_prompt("memory_extract.txt"),
        rewrite_prompt=load_prompt("query_rewrite.txt"),
        summary_prompt=load_prompt("summary_update.txt"),
        graph_prompt=load_prompt("graph_extract.txt"),
    )
    driver.on_startup(runtime.start)
    driver.on_shutdown(runtime.stop)
    interaction = InteractionSettings.from_env()
    scheduler = ChatScheduler(
        debounce_seconds=interaction.debounce_seconds,
        cooldown_seconds=interaction.cooldown_seconds,
        group_serialize=interaction.group_serialize,
    )
    driver.on_shutdown(scheduler.close)
    chat_module = ChatModule(responder=runtime, scheduler=scheduler)
    register_admin_routes(driver, lambda: runtime.admin_service, admin_settings)
    register_onebot_handlers(
        runtime,
        settings,
        memory_admin=runtime,
        tool_admin=runtime,
        chat_module=chat_module,
        profile_provider=lambda: runtime.profile_service,
    )

    nonebot.logger.info(
        "Inari bootstrap ready: OneBot v11 reverse WS endpoint /onebot/v11/ws"
    )
    return driver


def run() -> None:
    """run：实现组合根：唯一负责把端口实现接到驱动适配器上的位置对应逻辑。

    Returns:
        None。
    """
    build_application()
    nonebot.run()
