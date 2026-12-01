from aiohttp import web
from prometheus_client import CONTENT_TYPE_LATEST

from techo_bot.api.requests import json_object, require_api_key, text_field, user_id_field
from techo_bot.conversation.messages import ChatTransport, ChatUnreachable, TransportError
from techo_bot.linking.service import LinkService
from techo_bot.observability.metrics import Metrics

MAXIMUM_MESSAGE_LENGTH = 4096


class ServiceRoutes:
    def __init__(
        self, links: LinkService, transport: ChatTransport, metrics: Metrics, api_key: str
    ) -> None:
        self._links = links
        self._transport = transport
        self._metrics = metrics
        self._api_key = api_key

    def register(self, router: web.UrlDispatcher) -> None:
        router.add_get("/health", self.health, allow_head=False)
        router.add_get("/metrics", self.metrics, allow_head=False)
        router.add_post("/link-codes", self.create_link_code)
        router.add_post("/messages", self.send_message)

    async def health(self, request: web.Request) -> web.Response:
        return web.json_response({"status": "UP"})

    async def metrics(self, request: web.Request) -> web.Response:
        return web.Response(body=self._metrics.render(), headers={"Content-Type": CONTENT_TYPE_LATEST})

    async def create_link_code(self, request: web.Request) -> web.Response:
        require_api_key(request, self._api_key)
        user_id = user_id_field(await json_object(request))
        issued = await self._links.issue_code(user_id)
        body = {"code": issued.code, "expiresAt": issued.expires_at.isoformat(timespec="seconds")}
        return web.json_response(body, status=201, headers={"Cache-Control": "no-store"})

    async def send_message(self, request: web.Request) -> web.Response:
        require_api_key(request, self._api_key)
        body = await json_object(request)
        user_id = user_id_field(body)
        text = text_field(body, "text", MAXIMUM_MESSAGE_LENGTH)
        chat_id = await self._links.chat_for_user(user_id)
        if chat_id is None:
            return self._delivery("unlinked", delivered=False)
        try:
            await self._transport.send_text(chat_id, text)
        except ChatUnreachable:
            return self._delivery("unreachable", delivered=False)
        except TransportError:
            self._metrics.notifications.labels("failed").inc()
            raise
        return self._delivery("delivered", delivered=True)

    def _delivery(self, result: str, delivered: bool) -> web.Response:
        self._metrics.notifications.labels(result).inc()
        return web.json_response({"delivered": delivered})
