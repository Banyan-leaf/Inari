#!/usr/bin/env python3
# Inari · 应用运行时：管理异步资源、后台任务 worker 与 ChatResponder 的启停切换
# 文件：system/composition/runtime.py
# 版本：随 Inari 仓库统一管理
# 依赖：adapters.driven.ai.deepseek, adapters.driven.ai.openai_embedding, adapters.driven.graph.neo4j_graph, adapters.driven.mcp.client, adapters.driven.messaging.callback 等
# 联动：被 composition.bootstrap 导入
# 层级：Composition Root
"""应用运行时：管理异步资源、后台任务 worker 与 ChatResponder 的启停切换。"""

from __future__ import annotations

import asyncio
import contextlib
import logging

import asyncpg

from adapters.driven.ai.deepseek import DeepSeekClient
from adapters.driven.ai.openai_embedding import OpenAIEmbeddingProvider
from adapters.driven.graph.neo4j_graph import Neo4jGraphStore
from adapters.driven.mcp.client import HttpMcpClient, StdioMcpClient
from adapters.driven.messaging.callback import NullMessenger
from adapters.driven.persistence.postgres_admin import PostgresAdminRepository
from adapters.driven.persistence.postgres_profiles import PostgresProfileRepository
from adapters.driven.persistence.postgres_graph import PostgresGraphRepository
from adapters.driven.persistence.postgres_memory import PostgresMemoryStore
from adapters.driven.persistence.postgres_tools import PostgresToolRepository
from core.context.graph_builder import GraphContextBuilder
from core.context.memory_builder import MemoryContextBuilder
from ports.admin_repository import (
    AdminRepositoryPort,
    AuditRepository,
    McpRegistryRepository,
)
from ports.chat import ChatRequest, ChatResponder
from ports.context import ChatContextStore
from ports.graph import GraphMaintenancePort, GraphMaintenanceRepository
from ports.mcp import McpAdminPort
from ports.memory import MemoryCommandRepository
from ports.memory_admin import MemoryCommandRequest
from ports.messaging import Messaging
from ports.tools import (
    ToolApprovalDecision,
    ToolGatewayPort,
    ToolRegistryAdminPort,
)
from shared.admin_settings import AdminSettings
from shared.chat_settings import ChatRuntimeSettings
from shared.db_settings import PostgresSettings
from shared.embedding_settings import EmbeddingSettings
from shared.graph_settings import GraphSettings
from shared.llm_settings import DeepSeekSettings
from shared.mcp_settings import (
    McpServerConfig,
    McpSettings,
)
from shared.memory_settings import MemorySettings
from shared.neo4j_settings import Neo4jSettings
from shared.tool_settings import ToolSettings
from units.ChatUnit.reply_post_processor import ReplyPostProcessor
from units.ChatUnit.service import ChatService
from units.ChatUnit.tool_loop_coordinator import ToolLoopCoordinator
from units.ChatUnit.turn_persistence import TurnPersistenceService
from units.GraphUnit.extraction import GraphExtractor
from units.GraphUnit.service import GraphService
from units.ToolUnit.builtin import CountMemoriesTool, CurrentTimeTool, EchoTextTool
from units.ToolUnit.gateway import CallToolTool, SelectToolsTool
from units.ToolUnit.manager import McpManager
from units.McpUnit.service import McpUnit
from units.AdminUnit.service import AdminService
from units.AuditUnit.service import AuditService
from units.LlmUnit.service import LlmService
from units.ProfileUnit.service import ProfileService
from units.MemoryUnit.commands import MemoryCommandService
from units.MemoryUnit.extraction import MemoryExtractor
from units.MemoryUnit.query_rewrite import QueryRewriter
from units.MemoryUnit.retrieval import HybridMemoryRetriever

logger = logging.getLogger("inari.runtime")


# ============================================================================
# 1. 主要实现
# ============================================================================
class InariRuntime:
    """composition 层代理：启动前/模型未配置时使用占位回复。"""

    def __init__(
        self,
        *,
        placeholder: ChatResponder,
        deepseek_settings: DeepSeekSettings | None,
        embedding_settings: EmbeddingSettings | None,
        postgres_settings: PostgresSettings,
        neo4j_settings: Neo4jSettings | None,
        graph_settings: GraphSettings,
        tool_settings: ToolSettings,
        mcp_settings: McpSettings,
        admin_settings: AdminSettings,
        memory_settings: MemorySettings,
        chat_settings: ChatRuntimeSettings,
        chat_system_prompt: str,
        extraction_prompt: str,
        rewrite_prompt: str,
        summary_prompt: str,
        graph_prompt: str,
        messenger: Messaging | None = None,
    ) -> None:
        """初始化实例。"""
        self._placeholder = placeholder
        self._responder: ChatResponder = placeholder
        self._deepseek_settings = deepseek_settings
        self._embedding_settings = embedding_settings
        self._postgres_settings = postgres_settings
        self._neo4j_settings = neo4j_settings
        self._graph_settings = graph_settings
        self._tool_settings = tool_settings
        self._mcp_settings = mcp_settings
        self._admin_settings = admin_settings
        self._memory_settings = memory_settings
        self._chat_settings = chat_settings
        self._chat_system_prompt = chat_system_prompt
        self._extraction_prompt = extraction_prompt
        self._rewrite_prompt = rewrite_prompt
        self._summary_prompt = summary_prompt
        self._graph_prompt = graph_prompt
        self._messenger = messenger if messenger is not None else NullMessenger()

        self._llm: DeepSeekClient | None = None
        self._embedding_provider: OpenAIEmbeddingProvider | None = None
        self._pool: asyncpg.Pool | None = None
        self._chat_service: ChatService | None = None
        self._graph_service: GraphService | None = None
        self._tool_manager: McpManager | None = None
        self._mcp_unit: McpUnit | None = None
        self._memory_commands: MemoryCommandService | None = None
        self._admin_service: AdminService | None = None
        self._profile_service: ProfileService | None = None
        self._audit_service: AuditService | None = None
        self._worker_task: asyncio.Task[None] | None = None

    async def start(self) -> None:
        """start：实现应用运行时：管理异步资源、后台任务 worker 与 ChatResponder 的启停切换对应逻辑。

        Returns:
            None。
        """
        if self._deepseek_settings is None:
            logger.info(
                "DeepSeek is not configured; placeholder chat remains active"
            )
            return

        llm = DeepSeekClient(self._deepseek_settings)
        embedding_provider: OpenAIEmbeddingProvider | None = None
        if self._embedding_settings is not None:
            try:
                embedding_provider = OpenAIEmbeddingProvider(self._embedding_settings)
            except Exception:
                logger.exception(
                    "Embedding provider init failed; keyword-only retrieval remains active"
                )
        try:
            pool = await asyncpg.create_pool(
                **self._postgres_settings.connect_kwargs(),
                min_size=1,
                max_size=5,
            )
        except Exception:
            await llm.aclose()
            if embedding_provider is not None:
                await embedding_provider.aclose()
            logger.exception(
                "PostgreSQL unavailable; M1 chat disabled, placeholder remains active"
            )
            return

        store = PostgresMemoryStore(pool)
        admin_repository = PostgresAdminRepository(pool)
        chat_context_store: ChatContextStore = store
        memory_command_repository: MemoryCommandRepository = store
        admin_repository_port: AdminRepositoryPort = admin_repository
        audit_repository_port: AuditRepository = admin_repository
        mcp_registry_port: McpRegistryRepository = admin_repository
        graph_service: GraphService | None = None
        graph_repository: PostgresGraphRepository | None = None
        graph_maintenance_port: GraphMaintenancePort | None = None
        graph_repository_port: GraphMaintenanceRepository | None = None
        if self._graph_settings.enabled and self._neo4j_settings is not None:
            graph_store = Neo4jGraphStore(self._neo4j_settings)
            graph_repository = PostgresGraphRepository(
                pool,
                default_max_attempts=self._graph_settings.outbox_max_attempts,
            )
            graph_service = GraphService(
                repository=graph_repository,
                graph_store=graph_store,
                memory_store=store,
                extractor=GraphExtractor(llm, self._graph_prompt),
                context_builder=GraphContextBuilder(),
                settings=self._graph_settings,
            )
            graph_maintenance_port = graph_service
            graph_repository_port = graph_repository
            try:
                await graph_service.ensure_ready()
                requeued_graph = await graph_repository.requeue_graph_outbox_processing()
                requeued_extract = await graph_repository.requeue_graph_extract_processing()
                if requeued_graph or requeued_extract:
                    logger.info(
                        "Requeued interrupted graph jobs: outbox=%s extract=%s",
                        requeued_graph,
                        requeued_extract,
                    )
            except Exception:
                logger.exception(
                    "Neo4j graph startup check failed; worker will retry automatically"
                )

        tool_manager = McpManager(
            store=PostgresToolRepository(pool),
            settings=self._tool_settings,
        )
        tool_gateway_port: ToolGatewayPort = tool_manager
        tool_registry_port: ToolRegistryAdminPort = tool_manager
        if self._tool_settings.enabled:
            tool_manager.register(CurrentTimeTool())
            tool_manager.register(EchoTextTool())
            tool_manager.register(CountMemoriesTool(store))
            if self._tool_settings.two_level_enabled:
                tool_manager.register(SelectToolsTool(tool_gateway_port))
                tool_manager.register(CallToolTool(tool_gateway_port))

        def mcp_client_factory(server: McpServerConfig):
            return StdioMcpClient(server) if server.transport == "stdio" else HttpMcpClient(server)

        mcp_unit = McpUnit(
            tool_manager=tool_registry_port,
            admin_repository=mcp_registry_port,
            mcp_settings=self._mcp_settings,
            tool_settings=self._tool_settings,
            client_factory=mcp_client_factory,
        )
        mcp_admin_port: McpAdminPort = mcp_unit
        try:
            await mcp_unit.startup()
        except Exception:
            logger.exception("MCP server startup discovery failed")

        try:
            toggles = await admin_repository.load_tool_toggles()
            for tool_name, enabled in toggles.items():
                if tool_manager.get_tool(tool_name) is not None:
                    tool_manager.set_tool_enabled(tool_name, enabled)
        except Exception:
            logger.exception("Failed to load persisted tool toggles")
        try:
            tool_manager.set_tool_policies(await admin_repository.list_tool_policies())
        except Exception:
            logger.exception("Failed to load persisted tool policies")

        retriever = HybridMemoryRetriever(store, self._memory_settings)
        context_builder = MemoryContextBuilder(self._memory_settings)
        extractor = MemoryExtractor(llm, self._extraction_prompt)
        rewriter = (
            QueryRewriter(llm, self._rewrite_prompt)
            if self._chat_settings.query_rewrite_enabled
            else None
        )
        llm_unit = LlmService(llm=llm, store=store, chat_settings=self._chat_settings)
        reply_post_processor = ReplyPostProcessor(
            llm_unit=llm_unit,
            chat_settings=self._chat_settings,
        )
        turn_persistence = TurnPersistenceService(
            store=store,
            chat_settings=self._chat_settings,
        )
        tool_loop_coordinator = ToolLoopCoordinator(
            tool_manager=tool_manager,
            tool_settings=self._tool_settings,
            llm_unit=llm_unit,
        )
        chat_service = ChatService(
            llm=llm,
            store=chat_context_store,
            retriever=retriever,
            context_builder=context_builder,
            extractor=extractor,
            query_rewriter=rewriter,
            system_prompt=self._chat_system_prompt,
            summary_prompt=self._summary_prompt,
            chat_settings=self._chat_settings,
            memory_settings=self._memory_settings,
            embedding_provider=embedding_provider,
            graph_service=graph_service,
            tool_manager=tool_manager,
            tool_settings=self._tool_settings,
            llm_unit=llm_unit,
            reply_post_processor=reply_post_processor,
            turn_persistence=turn_persistence,
            tool_loop_coordinator=tool_loop_coordinator,
        )

        try:
            requeued = await store.requeue_processing_jobs()
            if requeued:
                logger.info(
                    "Requeued %s interrupted turn job(s) after startup", requeued
                )
        except Exception:
            logger.exception("Failed to requeue interrupted turn jobs")

        self._llm = llm
        self._embedding_provider = embedding_provider
        self._pool = pool
        self._chat_service = chat_service
        self._graph_service = graph_service
        self._tool_manager = tool_manager
        self._mcp_unit = mcp_unit
        self._responder = chat_service
        self._profile_service = ProfileService(PostgresProfileRepository(pool))
        audit_service = AuditService(admin_repository=audit_repository_port)
        self._audit_service = audit_service
        self._memory_commands = MemoryCommandService(
            memory_command_repository,
            embedding_provider=embedding_provider,
            graph_service=graph_maintenance_port,
            audit_service=audit_service,
        )
        self._admin_service = AdminService(
            memory_store=memory_command_repository,
            admin_repository=admin_repository_port,
            tool_manager=tool_registry_port,
            mcp_unit=mcp_admin_port,
            graph_repository=graph_repository_port,
            graph_enabled=graph_service is not None,
            embedding_provider=embedding_provider,
            embedding_settings=self._embedding_settings,
            deepseek_settings=self._deepseek_settings,
            graph_settings=self._graph_settings,
            tool_settings=self._tool_settings,
            admin_settings=self._admin_settings,
            chat_system_prompt=self._chat_system_prompt,
            extraction_prompt=self._extraction_prompt,
            rewrite_prompt=self._rewrite_prompt,
            summary_prompt=self._summary_prompt,
            graph_prompt=self._graph_prompt,
            responder=chat_service,
            approve_tool_with_resume=self.approve_tool_with_resume,
            deny_tool=self.deny_tool,
            messenger=self._messenger,
            audit_service=audit_service,
        )
        self._worker_task = asyncio.create_task(self._run_worker(chat_service))
        logger.info(
            "Inari chat ready: chat_model=%s utility_model=%s embedding=%s graph=%s tools=%s",
            self._deepseek_settings.chat_model,
            self._deepseek_settings.utility_model,
            (
                f"{self._embedding_settings.model}/{self._embedding_settings.dimension}d"
                if self._embedding_settings is not None
                else "keyword-only"
            ),
            "enabled" if graph_service is not None else "disabled",
            "enabled" if self._tool_settings.enabled else "disabled",
        )

    async def _run_worker(self, chat_service: ChatService) -> None:
        """_run_worker：应用运行时：管理异步资源、后台任务 worker 与 ChatResponder 的启停切换的内部辅助操作。

        Args:
            chat_service: 参数。（ChatService）

        Returns:
            None。
        """
        while True:
            processed = 0
            try:
                processed += await chat_service.run_pending_jobs(limit=5)
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("Turn job worker iteration failed")
            graph_processed = 0
            if self._graph_service is not None:
                try:
                    graph_processed = await self._graph_service.run_pending(limit=5)
                except asyncio.CancelledError:
                    raise
                except Exception:
                    logger.exception("Graph outbox worker iteration failed")
            try:
                if self._mcp_unit is not None:
                    await self._mcp_unit.maybe_reconnect()
            except asyncio.CancelledError:
                raise
            except Exception:
                logger.exception("MCP reconnect worker iteration failed")
            if processed + graph_processed == 0:
                await asyncio.sleep(self._chat_settings.job_poll_seconds)

    async def stop(self) -> None:
        """stop：实现应用运行时：管理异步资源、后台任务 worker 与 ChatResponder 的启停切换对应逻辑。

        Returns:
            None。
        """
        if self._worker_task is not None:
            self._worker_task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await self._worker_task
            self._worker_task = None
        if self._chat_service is not None:
            await self._chat_service.aclose()
            self._chat_service = None
        self._memory_commands = None
        if self._mcp_unit is not None:
            await self._mcp_unit.close()
            self._mcp_unit = None
        self._admin_service = None
        self._profile_service = None
        self._audit_service = None
        self._tool_manager = None
        if self._graph_service is not None:
            await self._graph_service.aclose()
            self._graph_service = None
        if self._embedding_provider is not None:
            await self._embedding_provider.aclose()
            self._embedding_provider = None
        if self._llm is not None:
            await self._llm.aclose()
            self._llm = None
        if self._pool is not None:
            await self._pool.close()
            self._pool = None
        self._responder = self._placeholder

    async def respond(self, request: ChatRequest) -> str:
        """respond：实现应用运行时：管理异步资源、后台任务 worker 与 ChatResponder 的启停切换对应逻辑。

        Args:
            request: 标准化请求对象。（ChatRequest）

        Returns:
            str。
        """
        return await self._responder.respond(request)

    async def show_memories(self, request: MemoryCommandRequest) -> str:
        """show_memories：实现应用运行时：管理异步资源、后台任务 worker 与 ChatResponder 的启停切换对应逻辑。

        Args:
            request: 标准化请求对象。（MemoryCommandRequest）

        Returns:
            str。
        """
        if self._memory_commands is None:
            return "记忆服务当前未就绪，请稍后再试。"
        try:
            return await self._memory_commands.show_memories(request)
        except Exception:
            logger.exception("show memories command failed")
            return "查看记忆时出现了一点问题，请稍后再试。"

    async def forget_me(self, request: MemoryCommandRequest) -> str:
        """forget_me：实现应用运行时：管理异步资源、后台任务 worker 与 ChatResponder 的启停切换对应逻辑。

        Args:
            request: 标准化请求对象。（MemoryCommandRequest）

        Returns:
            str。
        """
        if self._memory_commands is None:
            return "记忆服务当前未就绪，请稍后再试。"
        try:
            return await self._memory_commands.forget_me(request)
        except Exception:
            logger.exception("forget me command failed")
            return "清理记忆时出现了一点问题，请稍后再试。"

    async def forget_scope(self, request: MemoryCommandRequest) -> str:
        """forget_scope：实现应用运行时：管理异步资源、后台任务 worker 与 ChatResponder 的启停切换对应逻辑。

        Args:
            request: 标准化请求对象。（MemoryCommandRequest）

        Returns:
            str。
        """
        if self._memory_commands is None:
            return "记忆服务当前未就绪，请稍后再试。"
        try:
            return await self._memory_commands.forget_scope(request)
        except Exception:
            logger.exception("forget scope command failed")
            return "清理记忆时出现了一点问题，请稍后再试。"
    async def remember(self, request: MemoryCommandRequest, text: str) -> str:
        if self._memory_commands is None:
            return "记忆服务当前未就绪，请稍后再试。"
        try:
            return await self._memory_commands.remember(request, text)
        except Exception:
            logger.exception("remember command failed")
            return "记住这条内容时出现了一点问题，请稍后再试。"

    async def forget_matching(self, request: MemoryCommandRequest, query: str) -> str:
        if self._memory_commands is None:
            return "记忆服务当前未就绪，请稍后再试。"
        try:
            return await self._memory_commands.forget_matching(request, query)
        except Exception:
            logger.exception("forget matching command failed")
            return "清理指定记忆时出现了一点问题，请稍后再试。"

    async def correct(
        self, request: MemoryCommandRequest, memory_ref: str, new_content: str
    ) -> str:
        if self._memory_commands is None:
            return "记忆服务当前未就绪，请稍后再试。"
        try:
            return await self._memory_commands.correct(request, memory_ref, new_content)
        except Exception:
            logger.exception("correct memory command failed")
            return "更正记忆时出现了一点问题，请稍后再试。"

    async def approve_tool(
        self,
        approval_id: str,
        admin_user_id: str,
        confirmation_code: str | None = None,
    ) -> str:
        """approve_tool：实现应用运行时：管理异步资源、后台任务 worker 与 ChatResponder 的启停切换对应逻辑。

        Args:
            approval_id: 参数。（str）
            admin_user_id: 参数。（str）
            confirmation_code: 参数。（str | None）

        Returns:
            str。
        """
        if self._tool_manager is None:
            return "工具审批服务当前未就绪。"
        try:
            return await self._tool_manager.approve_tool(
                approval_id, admin_user_id, confirmation_code
            )
        except Exception:
            logger.exception("approve tool command failed")
            return "审批处理失败，请稍后再试。"

    async def approve_tool_with_resume(
        self,
        approval_id: str,
        admin_user_id: str,
        confirmation_code: str | None = None,
    ) -> ToolApprovalDecision:
        """approve_tool_with_resume：实现应用运行时：管理异步资源、后台任务 worker 与 ChatResponder 的启停切换对应逻辑。

        Args:
            approval_id: 参数。（str）
            admin_user_id: 参数。（str）
            confirmation_code: 参数。（str | None）

        Returns:
            ToolApprovalDecision。
        """
        if self._tool_manager is None:
            return ToolApprovalDecision("工具审批服务当前未就绪。")
        try:
            return await self._tool_manager.approve_tool_with_resume(
                approval_id, admin_user_id, confirmation_code
            )
        except Exception:
            logger.exception("approve tool with resume failed")
            return ToolApprovalDecision("审批处理失败，请稍后再试。")

    async def deny_tool(self, approval_id: str, admin_user_id: str) -> str:
        """deny_tool：实现应用运行时：管理异步资源、后台任务 worker 与 ChatResponder 的启停切换对应逻辑。

        Args:
            approval_id: 参数。（str）
            admin_user_id: 参数。（str）

        Returns:
            str。
        """
        if self._tool_manager is None:
            return "工具审批服务当前未就绪。"
        try:
            return await self._tool_manager.deny_tool(approval_id, admin_user_id)
        except Exception:
            logger.exception("deny tool command failed")
            return "审批处理失败，请稍后再试。"

    async def list_approvals(self, scope: str) -> str:
        """list_approvals：实现应用运行时：管理异步资源、后台任务 worker 与 ChatResponder 的启停切换对应逻辑。

        Args:
            scope: 记忆作用域。（str）

        Returns:
            str。
        """
        if self._tool_manager is None:
            return "工具审批服务当前未就绪。"
        try:
            return await self._tool_manager.list_approvals(scope)
        except Exception:
            logger.exception("list approvals command failed")
            return "读取待审批列表失败，请稍后再试。"

    async def list_all_approvals(self) -> str:
        """list_all_approvals：实现应用运行时：管理异步资源、后台任务 worker 与 ChatResponder 的启停切换对应逻辑。

        Returns:
            str。
        """
        if self._tool_manager is None:
            return "工具审批服务当前未就绪。"
        try:
            return await self._tool_manager.list_all_approvals()
        except Exception:
            logger.exception("list all approvals command failed")
            return "读取待审批列表失败，请稍后再试。"

    @property
    def profile_service(self) -> ProfileService | None:
        """profile_service：实现应用运行时：管理异步资源、后台任务 worker 与 ChatResponder 的启停切换对应逻辑。

        Returns:
            ProfileService | None。
        """
        return self._profile_service

    @property
    def admin_service(self) -> AdminService | None:
        """admin_service：实现应用运行时：管理异步资源、后台任务 worker 与 ChatResponder 的启停切换对应逻辑。

        Returns:
            AdminService | None。
        """
        return self._admin_service

    @property
    def audit_service(self) -> AuditService | None:
        """Return the live audit service after runtime startup."""
        return self._audit_service
