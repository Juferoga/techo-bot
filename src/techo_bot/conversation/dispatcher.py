import asyncio
import logging
from weakref import WeakValueDictionary

from techo_bot.conversation import texts
from techo_bot.conversation.commands import BotConversation
from techo_bot.conversation.messages import ChatTransport, IncomingMessage, TransportError
from techo_bot.linking.repository import StorageError
from techo_bot.observability.context import bound_context, current_context, new_context
from techo_bot.observability.log_setup import log_fields, stack_without_messages

logger = logging.getLogger(__name__)


class MessageDispatcher:
    def __init__(self, conversation: BotConversation, transport: ChatTransport) -> None:
        self._conversation = conversation
        self._transport = transport
        self._locks: WeakValueDictionary[int, asyncio.Lock] = WeakValueDictionary()

    async def dispatch(self, message: IncomingMessage) -> list[str]:
        lock = self._locks.get(message.chat_id)
        if lock is None:
            lock = self._locks[message.chat_id] = asyncio.Lock()
        async with lock:
            with bound_context(current_context() or new_context()):
                reply = await self._reply(message)
                await self._send(message.chat_id, reply)
        return [reply]

    async def _reply(self, message: IncomingMessage) -> str:
        try:
            return await self._conversation.reply(message)
        except StorageError as error:
            logger.error("La base de datos no respondió: %s", error)
        except Exception as error:
            logger.error(
                "Error inesperado al atender un mensaje: %s",
                type(error).__name__,
                extra=log_fields(stack=stack_without_messages(error)),
            )
        return texts.TEMPORARY_FAILURE

    async def _send(self, chat_id: int, reply: str) -> None:
        try:
            await self._transport.send_text(chat_id, reply)
        except TransportError as error:
            logger.warning("No se pudo enviar una respuesta: %s", type(error).__name__)
