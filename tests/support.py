import asyncio
from contextlib import asynccontextmanager

from aiohttp.test_utils import TestClient, TestServer

from techo_bot.app import build_application
from techo_bot.config import load_settings
from techo_bot.observability.metrics import Metrics
from techo_bot.portal.http import HttpPortalApi, create_session
from techo_bot.transports.fake import FakeTransport
from techo_bot.transports.telegram import TelegramChannel
from tests.doubles.clock import ManualClock
from tests.doubles.links import InMemoryLinkRepository
from tests.doubles.portal import API_KEY, PortalDouble
from tests.doubles.telegram import TOKEN, TelegramDouble
from tests.support_environment import environment

CHAT = 700100
USER = "inquilino.demo"
KEY = {"X-Api-Key": API_KEY}


class BotHarness:
    def __init__(self, mode, client, portal, repository, clock, transport, telegram, metrics):
        self.mode = mode
        self.client = client
        self.portal = portal
        self.repository = repository
        self.clock = clock
        self.transport = transport
        self.telegram = telegram
        self.metrics = metrics

    async def issue_code(self, user_id: str = USER) -> str:
        response = await self.client.post("/link-codes", json={"userId": user_id}, headers=KEY)
        return (await response.json())["code"]

    async def link(self, chat_id: int = CHAT, user_id: str = USER) -> None:
        await self.say(f"/vincular {await self.issue_code(user_id)}", chat_id)

    async def say(self, text: str, chat_id: int = CHAT) -> str:
        if self.mode == "fake":
            return await self._fake_update({"chatId": chat_id, "text": text})
        return await self._telegram_update(chat_id, text=text)

    async def send_photo(self, name: str = "gotera.jpg", chat_id: int = CHAT) -> str:
        if self.mode == "fake":
            return await self._fake_update({"chatId": chat_id, "photoFileName": name})
        sizes = [
            {"file_id": "small", "file_unique_id": "s", "width": 90, "height": 90},
            {"file_id": f"large-{name}", "file_unique_id": "l", "width": 800, "height": 800},
        ]
        return await self._telegram_update(chat_id, photo=sizes)

    async def _fake_update(self, body: dict) -> str:
        response = await self.client.post("/fake/updates", json=body)
        assert response.status == 200, await response.text()
        (reply,) = (await response.json())["replies"]
        return reply

    async def _telegram_update(self, chat_id: int, **content) -> str:
        before = len(self.telegram.sent)
        self.telegram.receive(chat_id, **content)
        async with asyncio.timeout(3):
            while len(self.telegram.sent) == before:
                await asyncio.sleep(0.002)
        recipient, reply = self.telegram.sent[before]
        assert recipient == chat_id
        return reply


@asynccontextmanager
async def running_bot(mode: str = "fake"):
    clock = ManualClock()
    repository = InMemoryLinkRepository()
    metrics = Metrics(mode)
    telegram = channel = None
    if mode == "fake":
        transport = FakeTransport(clock)
        settings = load_settings(environment())
    else:
        telegram = TelegramDouble()
        channel = TelegramChannel(TOKEN, telegram)
        transport = channel.transport
        settings = load_settings(environment(TELEGRAM_TOKEN=TOKEN))
    async with PortalDouble() as portal, create_session() as session:
        api = HttpPortalApi(session, portal.url, API_KEY, metrics)
        bot = build_application(settings, repository, api, transport, metrics, clock)
        async with TestClient(TestServer(bot.web, host="127.0.0.1")) as client:
            if channel is not None:
                await channel.start(bot.dispatcher.dispatch)
            try:
                yield BotHarness(mode, client, portal, repository, clock, transport, telegram, metrics)
            finally:
                if channel is not None:
                    await channel.stop()
