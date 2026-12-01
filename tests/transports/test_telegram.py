import asyncio

import pytest

from techo_bot.conversation import texts
from techo_bot.conversation.messages import PhotoRef, TransportError
from tests.support import CHAT, running_bot


async def test_polling_asks_only_for_messages_and_answers_private_chats():
    async with running_bot("telegram") as bot:
        bot.telegram.receive(-100, chat_type="group", text="/saldo")

        reply = await bot.say("/ayuda")

        assert reply == texts.HELP
        assert [chat for chat, _ in bot.telegram.sent] == [CHAT]
        polls = [parameters for name, parameters in bot.telegram.calls if name == "getUpdates"]
        assert polls[0]["allowed_updates"] == ["message"]


async def test_other_kinds_of_message_get_a_hint():
    async with running_bot("telegram") as bot:
        bot.telegram.receive(CHAT, sticker={
            "file_id": "s", "file_unique_id": "s", "width": 1, "height": 1,
            "is_animated": False, "is_video": False, "type": "regular",
        })
        async with asyncio.timeout(3):
            while not bot.telegram.sent:
                await asyncio.sleep(0.002)

        assert bot.telegram.sent == [(CHAT, texts.NOTHING_IN_PROGRESS)]


async def test_a_failed_download_is_a_transport_error():
    async with running_bot("telegram") as bot:
        bot.telegram.failures["getFile"] = (400, "Bad Request: file is too big")

        with pytest.raises(TransportError):
            await bot.transport.fetch_photo(PhotoRef("large", "a.jpg", "image/jpeg"))


async def test_a_reply_that_cannot_be_sent_does_not_stop_the_bot():
    async with running_bot("telegram") as bot:
        bot.telegram.failures["sendMessage"] = (500, "Internal Server Error")
        bot.telegram.receive(CHAT, text="/ayuda")
        async with asyncio.timeout(3):
            while not any(name == "sendMessage" for name, _ in bot.telegram.calls):
                await asyncio.sleep(0.002)
        del bot.telegram.failures["sendMessage"]

        assert await bot.say("/ayuda") == texts.HELP
