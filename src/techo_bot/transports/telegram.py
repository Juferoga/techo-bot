import logging
from collections.abc import Awaitable, Callable

from telegram import Bot, Message, Update
from telegram.error import BadRequest, Forbidden, TelegramError
from telegram.ext import Application, ContextTypes, MessageHandler, filters
from telegram.request import BaseRequest

from techo_bot.conversation.messages import ChatUnreachable, IncomingMessage, PhotoRef, TransportError

CONCURRENT_UPDATES = 32

logger = logging.getLogger(__name__)

OnMessage = Callable[[IncomingMessage], Awaitable[object]]


def to_incoming(message: Message) -> IncomingMessage:
    if message.photo:
        largest = message.photo[-1]
        photo = PhotoRef(largest.file_id, f"foto-{largest.file_unique_id}.jpg", "image/jpeg")
        return IncomingMessage(message.chat_id, photo=photo)
    return IncomingMessage(message.chat_id, text=message.text)


class TelegramTransport:
    def __init__(self, bot: Bot) -> None:
        self._bot = bot

    async def send_text(self, chat_id: int, text: str) -> None:
        try:
            await self._bot.send_message(chat_id=chat_id, text=text)
        except Forbidden:
            raise ChatUnreachable("Forbidden") from None
        except BadRequest as error:
            if "chat not found" in error.message.lower():
                raise ChatUnreachable("ChatNotFound") from None
            raise TransportError("BadRequest") from None
        except TelegramError as error:
            raise TransportError(type(error).__name__) from None

    async def fetch_photo(self, photo: PhotoRef) -> bytes:
        try:
            file = await self._bot.get_file(photo.reference)
            return bytes(await file.download_as_bytearray())
        except TelegramError as error:
            raise TransportError(type(error).__name__) from None


async def _log_handler_error(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    logger.error("Falló un mensaje de Telegram: %s", type(context.error).__name__)


class TelegramChannel:
    def __init__(self, token: str, request: BaseRequest | None = None) -> None:
        builder = Application.builder().token(token).concurrent_updates(CONCURRENT_UPDATES)
        if request is not None:
            builder = builder.request(request).get_updates_request(request)
        self.application = builder.build()
        self.transport = TelegramTransport(self.application.bot)

    async def start(self, on_message: OnMessage) -> None:
        async def handle(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
            await on_message(to_incoming(update.message))

        self.application.add_handler(
            MessageHandler(filters.UpdateType.MESSAGE & filters.ChatType.PRIVATE, handle)
        )
        self.application.add_error_handler(_log_handler_error)
        await self.application.initialize()
        await self.application.updater.start_polling(allowed_updates=[Update.MESSAGE])
        await self.application.start()

    async def stop(self) -> None:
        if self.application.updater.running:
            await self.application.updater.stop()
        if self.application.running:
            await self.application.stop()
        await self.application.shutdown()
