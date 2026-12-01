from typing import Any

from aiohttp import web

from techo_bot.api.requests import invalid_field, json_object, text_field
from techo_bot.conversation.dispatcher import MessageDispatcher
from techo_bot.conversation.messages import IncomingMessage
from techo_bot.transports.fake import FakeTransport, fake_photo

MAXIMUM_TEXT_LENGTH = 4096
MAXIMUM_FILE_NAME_LENGTH = 200
CHAT_ID_LIMIT = 2**63


def _incoming(body: dict[str, Any]) -> IncomingMessage:
    chat_id = body.get("chatId")
    if type(chat_id) is not int or not -CHAT_ID_LIMIT <= chat_id < CHAT_ID_LIMIT:
        raise invalid_field("chatId", "Debe ser un número entero.")
    if body.get("photoFileName") is not None:
        file_name = text_field(body, "photoFileName", MAXIMUM_FILE_NAME_LENGTH)
        return IncomingMessage(chat_id, photo=fake_photo(file_name))
    if body.get("text") is None:
        raise invalid_field("text", "Envía text o photoFileName.")
    return IncomingMessage(chat_id, text=text_field(body, "text", MAXIMUM_TEXT_LENGTH))


class FakeRoutes:
    def __init__(self, dispatcher: MessageDispatcher, transport: FakeTransport) -> None:
        self._dispatcher = dispatcher
        self._transport = transport

    def register(self, router: web.UrlDispatcher) -> None:
        router.add_post("/fake/updates", self.receive_update)
        router.add_get("/fake/outbox", self.outbox, allow_head=False)

    async def receive_update(self, request: web.Request) -> web.Response:
        message = _incoming(await json_object(request))
        return web.json_response({"replies": await self._dispatcher.dispatch(message)})

    async def outbox(self, request: web.Request) -> web.Response:
        messages = [
            {
                "chatId": message.chat_id,
                "text": message.text,
                "sentAt": message.sent_at.isoformat(timespec="seconds"),
            }
            for message in self._transport.outbox
        ]
        return web.json_response({"messages": messages})
