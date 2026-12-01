import asyncio

import pytest

from techo_bot.conversation import texts
from techo_bot.transports.test_image import generate_test_png
from tests.doubles.portal import SIGNED_QUERY, lease
from tests.doubles.telegram import PHOTO_BYTES
from tests.support import CHAT, USER, running_bot


async def reach_photo_step(bot, description="Hay una gotera en el baño"):
    await bot.link()
    await bot.say("/solicitud")
    await bot.say("1")
    await bot.say(description)


@pytest.mark.parametrize("mode", ["fake", "telegram"])
async def test_guided_request_with_photos_behaves_the_same_in_both_modes(mode):
    async with running_bot(mode) as bot:
        bot.portal.leases = [lease(1, USER), lease(2, USER)]
        await bot.link()

        assert "2. Edificio de Prueba 2, unidad 102" in await bot.say("/solicitud")
        assert await bot.say("2") == texts.ask_category()
        assert await bot.say("1") == texts.ASK_DESCRIPTION
        assert await bot.say("Hay una gotera en el baño") == texts.ASK_PHOTOS.format(maximum=5)
        assert await bot.send_photo("uno.jpg") == texts.PHOTO_RECEIVED.format(count=1, maximum=5)
        assert await bot.send_photo("dos.jpg") == texts.PHOTO_RECEIVED.format(count=2, maximum=5)
        assert bot.portal.requests == []
        assert await bot.say("listo") == f"{texts.REQUEST_CREATED} Fotos adjuntas: 2."

        (request,) = bot.portal.requests
        assert request["leaseId"] == bot.portal.leases[1]["id"]
        assert (request["category"], request["user"]) == ("PLUMBING", USER)
        assert [item["confirmed"] for item in bot.portal.attachments.values()] == [True, True]
        content_type = "image/png" if mode == "fake" else "image/jpeg"
        content = generate_test_png() if mode == "fake" else PHOTO_BYTES
        for upload in bot.portal.uploads:
            assert upload["content"] == content
            assert upload["headers"]["Content-Type"] == content_type
            assert upload["raw_path"].endswith("?" + SIGNED_QUERY)
            assert "X-Api-Key" not in upload["headers"]
            assert "Remote-User" not in upload["headers"]
        assert bot.portal.violations == []
        assert await bot.say("listo") == texts.NOTHING_IN_PROGRESS


async def test_commands_that_need_an_account_ask_to_link_first():
    async with running_bot() as bot:
        assert await bot.say("/saldo") == texts.NOT_LINKED
        assert await bot.say("/solicitud") == texts.NOT_LINKED
        assert bot.portal.calls == []


async def test_general_commands_show_help_and_the_academic_notice():
    async with running_bot() as bot:
        assert texts.ACADEMIC_NOTICE in await bot.say("/start")
        assert await bot.say("/ayuda@techo_demo_bot") == texts.HELP
        assert texts.ACADEMIC_NOTICE in texts.HELP
        assert await bot.say("/borrar") == texts.UNKNOWN_COMMAND
        assert await bot.say("/vincular") == texts.LINK_USAGE
        assert await bot.say("hola") == texts.NOTHING_IN_PROGRESS


async def test_balance_is_shown_for_the_linked_user():
    async with running_bot() as bot:
        await bot.link()

        reply = await bot.say("/saldo")

        assert reply.splitlines() == [
            "Saldo pendiente: $1.250.000",
            "En mora: $0",
            "Cuentas de cobro abiertas: 1",
            "Próximo vencimiento: 05/12/2026",
        ]
        assert bot.portal.headers[-1]["Remote-User"] == USER
        assert bot.portal.violations == []


@pytest.mark.parametrize(
    ("status", "expected"), [(403, texts.PORTAL_FORBIDDEN), (503, texts.PORTAL_UNAVAILABLE)]
)
async def test_portal_failures_are_explained(status, expected):
    async with running_bot() as bot:
        await bot.link()
        bot.portal.fail("/bot/balance", status)
        bot.portal.fail("/bot/leases", status)

        assert await bot.say("/saldo") == expected
        assert await bot.say("/solicitud") == expected


async def test_invalid_answers_repeat_the_question_without_losing_progress():
    async with running_bot() as bot:
        bot.portal.leases = [lease(1, USER), lease(2, USER)]
        await bot.link()
        await bot.say("/solicitud")

        assert "Responde con el número del contrato" in await bot.say("7")
        assert await bot.send_photo() == texts.UNEXPECTED_PHOTO
        await bot.say("1")
        assert await bot.say("plomería") == texts.ask_category()
        await bot.say("5")
        assert "máximo 2000" in await bot.say("x" * 2001)
        await bot.say("Se rompió la chapa")
        assert await bot.say("ya") == texts.PHOTOS_HINT
        for _ in range(5):
            await bot.send_photo()
        assert await bot.send_photo() == texts.TOO_MANY_PHOTOS.format(maximum=5)
        await bot.say("LISTO")

        assert len(bot.portal.uploads) == 5
        assert bot.portal.requests[0]["category"] == "OTHER"


async def test_cancel_sends_nothing_and_users_without_leases_cannot_start():
    async with running_bot() as bot:
        await reach_photo_step(bot)

        assert await bot.say("Cancelar") == texts.CANCELLED
        assert await bot.say("listo") == texts.NOTHING_IN_PROGRESS
        assert bot.portal.requests == []

        bot.portal.leases = []
        assert await bot.say("/solicitud") == texts.NO_ACTIVE_LEASES


async def test_unconfirmed_creation_keeps_the_draft_for_a_retry():
    async with running_bot() as bot:
        await reach_photo_step(bot)
        bot.portal.fail("/bot/maintenance-requests", 502)

        assert await bot.say("listo") == texts.REQUEST_UNCONFIRMED
        assert await bot.say("listo") == texts.REQUEST_CREATED
        assert len(bot.portal.requests) == 1


async def test_rejected_creation_ends_the_conversation():
    async with running_bot() as bot:
        await reach_photo_step(bot)
        bot.portal.fail("/bot/maintenance-requests", 422)

        assert await bot.say("listo") == texts.REQUEST_REJECTED
        assert await bot.say("listo") == texts.NOTHING_IN_PROGRESS


async def test_a_failed_photo_does_not_duplicate_the_request():
    async with running_bot() as bot:
        await reach_photo_step(bot)
        await bot.send_photo()
        await bot.send_photo()
        bot.portal.fail("/storage/maintenance/{attachment}", 500)

        reply = await bot.say("listo")

        assert reply == f"{texts.REQUEST_CREATED} {texts.PHOTOS_MISSING.format(attached=1, total=2)}"
        assert len(bot.portal.requests) == 1
        assert await bot.say("listo") == texts.NOTHING_IN_PROGRESS


async def test_simultaneous_submissions_create_a_single_request():
    async with running_bot() as bot:
        await reach_photo_step(bot)

        replies = await asyncio.gather(bot.say("listo"), bot.say("listo"))

        assert sorted(replies) == sorted([texts.REQUEST_CREATED, texts.NOTHING_IN_PROGRESS])
        assert len(bot.portal.requests) == 1


async def test_draft_is_dropped_when_the_account_moves_to_another_chat():
    async with running_bot() as bot:
        await reach_photo_step(bot)
        await bot.link(chat_id=CHAT + 1)

        assert await bot.say("listo") == texts.LINK_CHANGED
        assert bot.portal.requests == []


async def test_idle_draft_expires():
    async with running_bot() as bot:
        await reach_photo_step(bot)
        bot.clock.advance(minutes=31)

        assert await bot.say("listo") == texts.NOTHING_IN_PROGRESS


async def test_database_failure_answers_with_a_temporary_error():
    async with running_bot() as bot:
        bot.repository.broken = True

        assert await bot.say("/saldo") == texts.TEMPORARY_FAILURE
