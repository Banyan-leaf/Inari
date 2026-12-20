"""AstrBot 插件：把 aiocqhttp（SnowLuma）事件桥接到 Inari 核心。"""

from __future__ import annotations

import asyncio
import os
import sys
from pathlib import Path

from astrbot.api import logger
from astrbot.api.event import AstrMessageEvent, MessageChain, filter
from astrbot.api.message_components import At, File, Plain, Reply
from astrbot.api.star import Context, Star, register
from quart import Quart

INARI_HOME = Path(os.environ.get("INARI_HOME", "/app"))
SYSTEM_DIR = INARI_HOME / "system"
if str(SYSTEM_DIR) not in sys.path:
    sys.path.insert(0, str(SYSTEM_DIR))

from adapters.driven.messaging.callback import CallbackMessenger  # noqa: E402
from adapters.driven.run_studio import RunStudioProvisioner  # noqa: E402
from adapters.driving.http.admin import register_admin_routes  # noqa: E402
from adapters.driving.http.health import register_health_route  # noqa: E402
from adapters.driving.message_dispatcher import MessageDispatcher  # noqa: E402
from adapters.driving.triggers import RecentSentMessages  # noqa: E402
from composition.bootstrap import build_application  # noqa: E402
from core.router.models import InboundRoute  # noqa: E402
from core.utils.text import (  # noqa: E402
    display_name_for,
    normalize_display_name,
    split_reply_text,
)
from ports.memory import MemoryScope  # noqa: E402
from shared.admin_settings import AdminSettings  # noqa: E402
from verticals.CommandScenario.service import CommandScenarioService  # noqa: E402
from ports.run_studio import RunStudioRequest  # noqa: E402
from verticals.RunStudioScenario.service import RunStudioScenario  # noqa: E402


def _extract_sender_fields(raw: object) -> tuple[str | None, str | None]:
    """尽力从 OneBot 原始事件里取出群名片与昵称。"""

    sender: object = None
    if isinstance(raw, dict):
        sender = raw.get("sender")
    if isinstance(sender, dict):
        card = sender.get("card") or sender.get("name")
        nickname = sender.get("nickname")
    else:
        card = getattr(sender, "card", None) or getattr(sender, "name", None)
        nickname = getattr(sender, "nickname", None)
    return (
        normalize_display_name(card) or None if card else None,
        normalize_display_name(nickname) or None,
    )


class _AstrBotRunStudioDelivery:
    """Translate scenario delivery calls into AstrBot message components."""

    def __init__(self, event: AstrMessageEvent) -> None:
        self._event = event

    async def send_text(self, user_id: str, text: str) -> None:
        components = []
        if self._event.get_group_id():
            components.append(At(qq=str(user_id)))
            components.append(Plain(" " + text))
        else:
            components.append(Plain(text))
        await self._event.send(MessageChain(components))

    async def send_file(
        self,
        user_id: str,
        caption: str,
        file_path: Path,
        file_name: str,
    ) -> None:
        await self.send_text(user_id, caption)
        await self._event.send(
            MessageChain([File(name=file_name, file=str(file_path))])
        )


@register(
    "astrbot_plugin_inari",
    "Inari",
    "将 aiocqhttp（SnowLuma）QQ 消息桥接到 Inari 自研对话/记忆/图谱核心",
    "1.0.0",
)
class InariPlugin(Star):
    """Inari 接入插件：AstrBot 只做平台框架，业务全部交给 Inari 核心。"""

    def __init__(self, context: Context, config: dict | None = None) -> None:
        super().__init__(context, config)
        self._application = None
        self._dispatcher: MessageDispatcher | None = None
        self._messenger: CallbackMessenger | None = None
        self._platform_id: str = ""
        self._http_task: asyncio.Task[None] | None = None
        self._http_shutdown: asyncio.Event | None = None
        self._recents = RecentSentMessages()
        self._run_studio_scenario: RunStudioScenario | None = None
        raw_aliases = os.getenv("TEXT_MENTION_ALIASES", "稻荷,白麗月汐")
        self._text_mentions = tuple(
            alias.strip() for alias in raw_aliases.split(",") if alias.strip()
        )

    async def initialize(self) -> None:
        self._messenger = CallbackMessenger(self._send_to_scope)
        self._application = build_application(messenger=self._messenger)
        await self._application.start()
        self._dispatcher = MessageDispatcher(
            responder=self._application.runtime,
            settings=self._application.settings,
            memory_admin=self._application.runtime,
            tool_admin=self._application.runtime,
            chat_module=self._application.chat_scenario,
            profile_provider=lambda: (
                self._application.runtime.profile_service
                if self._application is not None
                else None
            ),
            command_scenario=CommandScenarioService(
                responder=self._application.runtime,
                memory_admin=self._application.runtime,
                tool_admin=self._application.runtime,
                profile_provider=lambda: (
                    self._application.runtime.profile_service
                    if self._application is not None
                    else None
                ),
                send_to_scope=self._messenger.send_to_scope,
            ),
        )
        self._run_studio_scenario = RunStudioScenario(
            RunStudioProvisioner.from_env(),
            audit=self._application.runtime.audit_service,
        )
        self._start_http_server()
        logger.info("Inari core bridge initialized")

    async def terminate(self) -> None:
        if self._http_shutdown is not None:
            self._http_shutdown.set()
        if self._http_task is not None:
            self._http_task.cancel()
            try:
                await self._http_task
            except (asyncio.CancelledError, Exception):
                pass
            self._http_task = None
        if self._application is not None:
            await self._application.stop()
            self._application = None
        logger.info("Inari core bridge stopped")

    def _start_http_server(self) -> None:
        app = Quart("inari")
        register_health_route(app)
        register_admin_routes(
            app,
            lambda: (
                self._application.runtime.admin_service
                if self._application is not None
                else None
            ),
            AdminSettings.from_env(),
        )
        self._http_shutdown = asyncio.Event()

        async def serve() -> None:
            from hypercorn.asyncio import serve as hypercorn_serve
            from hypercorn.config import Config

            config = Config()
            config.bind = [f"0.0.0.0:{os.getenv('INARI_HTTP_PORT', '8080')}"]
            config.accesslog = None
            await hypercorn_serve(
                app, config, shutdown_trigger=self._http_shutdown.wait
            )

        self._http_task = asyncio.create_task(serve())

    def _discover_platform_id(self) -> str:
        try:
            for platform in self.context.platform_manager.platform_insts:
                meta = platform.meta()
                if meta.name == "aiocqhttp":
                    return str(meta.id)
        except Exception:  # noqa: BLE001 - best-effort discovery
            logger.exception("failed to discover aiocqhttp platform id")
        return ""

    async def _send_to_scope(self, scope: str, text: str) -> bool:
        try:
            parsed = MemoryScope.parse(scope)
            target_id = str(int(parsed.id))
        except (ValueError, TypeError):
            return False
        platform_id = self._platform_id or self._discover_platform_id()
        if not platform_id:
            return False
        message_type = "GroupMessage" if parsed.type == "group" else "FriendMessage"
        session = f"{platform_id}:{message_type}:{target_id}"
        try:
            return bool(await self.context.send_message(session, MessageChain().message(text)))
        except Exception:  # noqa: BLE001 - proactive delivery is best-effort
            logger.exception("Inari proactive send failed")
            return False

    async def _fetch_live_sender(
        self, event: AstrMessageEvent, group_id: str, sender_id: str
    ) -> tuple[str | None, str | None] | None:
        """通过 OneBot API 强制刷新发送者昵称/群名片，避免平台事件缓存旧值。"""

        bot = getattr(event, "bot", None)
        if bot is None:
            return None
        # 群聊不再逐条强制拉取群成员列表：大群会触发 SnowLuma 全量刷新并超时，
        # 从而卡住整条群消息处理链路。群名片/昵称直接使用事件自带值。
        if group_id:
            return None
        try:
            info = await asyncio.wait_for(
                bot.call_action(
                    "get_stranger_info",
                    user_id=int(sender_id),
                    no_cache=True,
                ),
                timeout=3.0,
            )
            if isinstance(info, dict):
                nickname = normalize_display_name(
                    info.get("nick") or info.get("nickname")
                ) or None
                return None, nickname
        except Exception:  # noqa: BLE001 - fall back to event payload on API failure
            logger.debug("live sender profile refresh failed", exc_info=True)
        return None

    def _route_from_event(
        self,
        event: AstrMessageEvent,
        live_sender: tuple[str | None, str | None] | None = None,
    ) -> InboundRoute:
        message_obj = event.message_obj
        sender_id = str(event.get_sender_id())
        self_id = str(event.get_self_id())
        group_id = str(event.get_group_id() or "")
        is_group = bool(group_id)
        card, nickname = _extract_sender_fields(message_obj.raw_message)
        if live_sender is not None:
            live_card, live_nickname = live_sender
            card = live_card or card
            nickname = live_nickname or nickname
        nickname = nickname or normalize_display_name(message_obj.sender.nickname) or None
        display_name = display_name_for(
            card=card,
            nickname=nickname,
            user_id=sender_id,
            is_group=is_group,
        )
        components = list(message_obj.message or [])
        mentioned_bot = is_group and any(
            isinstance(item, At) and str(item.qq) == self_id for item in components
        )
        reply_to_bot = is_group and any(
            isinstance(item, Reply)
            and (
                str(item.sender_id) == self_id
                or (str(item.id).isdigit() and int(item.id) in self._recents)
            )
            for item in components
        )
        text = event.get_message_str().strip()
        if is_group and not mentioned_bot and not reply_to_bot:
            # 手机/输入法直接打出的 "@稻荷" 有时只是纯文本而非 OneBot At 段。
            for alias in self._text_mentions:
                prefix = f"@{alias}"
                if text.startswith(prefix):
                    rest = text[len(prefix):].lstrip(" \t\r\n,，:：")
                    if rest:
                        mentioned_bot = True
                        text = rest
                    break
        return InboundRoute(
            scope=f"group:{group_id}" if is_group else f"private:{sender_id}",
            user_id=sender_id,
            text=text,
            is_admin=sender_id in self._application.settings.superusers,
            is_group=is_group,
            mentioned_bot=mentioned_bot,
            reply_to_bot=reply_to_bot,
            from_self=sender_id == self_id,
            display_name=display_name,
            group_card=card,
            nickname=nickname,
        )


    async def _maybe_handle_run_studio(
        self,
        event: AstrMessageEvent,
        route: InboundRoute,
    ) -> bool:
        """Translate a normalized route into the Run Studio use case."""

        if self._run_studio_scenario is None or self._application is None:
            return False
        request = RunStudioRequest(
            user_id=route.user_id,
            text=route.text,
            command_prefixes=self._application.settings.command_prefixes,
            from_self=route.from_self,
            is_group=route.is_group,
            mentioned_bot=route.mentioned_bot,
            reply_to_bot=route.reply_to_bot,
            display_name=route.display_name,
            group_card=route.group_card,
            nickname=route.nickname,
        )
        return await self._run_studio_scenario.handle(
            request,
            _AstrBotRunStudioDelivery(event),
        )

    @filter.event_message_type(filter.EventMessageType.ALL, priority=100)
    async def on_message(self, event: AstrMessageEvent) -> None:
        """所有 aiocqhttp 消息进入 Inari 路由；阻止 AstrBot 自带 LLM 抢答。"""

        if event.get_platform_name() != "aiocqhttp":
            return
        if self._application is None or self._dispatcher is None:
            return
        self._platform_id = str(event.get_platform_id() or self._platform_id)
        try:
            sender_id = str(event.get_sender_id())
            group_id = str(event.get_group_id() or "")
            live_sender = None
            if sender_id != str(event.get_self_id()):
                live_sender = await self._fetch_live_sender(
                    event, group_id, sender_id
                )
            route = self._route_from_event(event, live_sender)
            if await self._maybe_handle_run_studio(event, route):
                return
            message_id = None
            raw_id = str(getattr(event.message_obj, "message_id", "") or "")
            if raw_id.isdigit():
                message_id = int(raw_id)
            replies = await self._dispatcher.handle(route, source_msg_id=message_id)
            for reply in replies:
                for chunk in split_reply_text(reply):
                    await event.send(MessageChain().message(chunk))
        except Exception:  # noqa: BLE001 - keep the framework alive on one failure
            logger.exception("Inari message handling failed")
        finally:
            event.stop_event()
