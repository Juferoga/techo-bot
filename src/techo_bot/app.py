import asyncio
import logging
from dataclasses import dataclass

from aiohttp import web

from techo_bot.api.middleware import observability_middleware
from techo_bot.api.routes import ServiceRoutes
from techo_bot.clock import Clock, bogota_now
from techo_bot.config import Settings
from techo_bot.conversation.commands import BotConversation
from techo_bot.conversation.dispatcher import MessageDispatcher
from techo_bot.conversation.drafts import DraftStore
from techo_bot.conversation.maintenance import MaintenanceConversation
from techo_bot.conversation.messages import ChatTransport
from techo_bot.linking.postgres import PostgresLinkRepository, create_pool
from techo_bot.linking.repository import LinkRepository
from techo_bot.linking.service import LinkService
from techo_bot.observability.metrics import Metrics
from techo_bot.portal.api import PortalApi
from techo_bot.portal.http import HttpPortalApi, create_session

MAXIMUM_BODY_BYTES = 64 * 1024
LISTEN_ADDRESS = "0.0.0.0"

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class BotApplication:
    web: web.Application
    dispatcher: MessageDispatcher


def build_application(
    settings: Settings,
    repository: LinkRepository,
    portal: PortalApi,
    transport: ChatTransport,
    metrics: Metrics,
    clock: Clock = bogota_now,
) -> BotApplication:
    links = LinkService(repository, clock, metrics)
    drafts = DraftStore(clock)
    maintenance = MaintenanceConversation(portal, transport, drafts)
    conversation = BotConversation(links, portal, maintenance, drafts, metrics)
    dispatcher = MessageDispatcher(conversation, transport)
    application = web.Application(
        middlewares=[observability_middleware(metrics)], client_max_size=MAXIMUM_BODY_BYTES
    )
    ServiceRoutes(links, transport, metrics, settings.api_key).register(application.router)
    if settings.fake_mode:
        from techo_bot.api.fake_routes import FakeRoutes

        FakeRoutes(dispatcher, transport).register(application.router)
    return BotApplication(application, dispatcher)


async def run(settings: Settings, stop: asyncio.Event, telegram_request: object = None) -> None:
    mode = "fake" if settings.fake_mode else "telegram"
    metrics = Metrics(mode)
    channel = None
    if settings.fake_mode:
        from techo_bot.transports.fake import FakeTransport

        transport: ChatTransport = FakeTransport(bogota_now)
    else:
        from techo_bot.transports.telegram import TelegramChannel

        channel = TelegramChannel(settings.telegram_token, telegram_request)
        transport = channel.transport
    pool = await create_pool(settings.database)
    async with create_session() as session:
        portal = HttpPortalApi(session, settings.portal_api_url, settings.api_key, metrics)
        bot = build_application(settings, PostgresLinkRepository(pool), portal, transport, metrics)
        runner = web.AppRunner(bot.web, access_log=None)
        try:
            await runner.setup()
            await web.TCPSite(runner, LISTEN_ADDRESS, settings.port).start()
            if channel is not None:
                await channel.start(bot.dispatcher.dispatch)
            logger.info("Bot escuchando en el puerto %s en modo %s", settings.port, mode)
            await stop.wait()
        finally:
            if channel is not None:
                await channel.stop()
            await runner.cleanup()
            await pool.close()
