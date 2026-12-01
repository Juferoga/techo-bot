import asyncio
import io
import json
import logging

import pytest

from techo_bot import __main__ as entry_point
from techo_bot.app import run
from techo_bot.config import load_settings
from techo_bot.observability.log_setup import Redactor, configure_logging
from tests.doubles.telegram import TOKEN, TelegramDouble
from tests.support import environment


def test_secrets_are_hidden_in_messages_arguments_and_tracebacks(restore_logging):
    stream = io.StringIO()
    configure_logging(Redactor(TOKEN, ("toy-api-key-for-tests",)), stream)
    logger = logging.getLogger("prueba")
    other_token = "987654321:" + "z" * 35

    logger.info("POST https://api.telegram.org/bot%s/getUpdates", TOKEN)
    logger.info("otro %s y llave %s", other_token, "toy-api-key-for-tests")
    logger.info("PUT http://s3:9000/a?X-Amz-Signature=abc123&x=1")
    try:
        try:
            raise ValueError(f"origen {TOKEN}")
        except ValueError as error:
            raise RuntimeError(f"fallo con {TOKEN}") from error
    except RuntimeError:
        logger.exception("Error")
    logging.getLogger("httpx").info("HTTP Request: %s", TOKEN)

    output = stream.getvalue()
    assert not [value for value in (TOKEN, other_token, "toy-api-key-for-tests", "abc123") if value in output]
    lines = [json.loads(line) for line in output.splitlines()]
    assert len(lines) == 4
    assert "RuntimeError" in lines[-1]["exception"]


def test_a_rejected_token_never_reaches_the_logs(monkeypatch, capsys, restore_logging):
    telegram = TelegramDouble()
    telegram.failures["getMe"] = (401, "Unauthorized")

    async def serve(settings):
        await run(settings, asyncio.Event(), telegram)

    monkeypatch.setattr(entry_point, "_serve", serve)
    for name, value in environment(TELEGRAM_TOKEN=TOKEN, PORT=str(free_port())).items():
        monkeypatch.setenv(name, value)

    status = entry_point.main()

    captured = capsys.readouterr()
    assert status == 1
    assert "InvalidToken" in captured.out
    assert "[oculto]" in captured.out
    assert TOKEN not in captured.out + captured.err


async def test_telegram_mode_starts_and_stops_without_logging_the_token(restore_logging):
    stream = io.StringIO()
    configure_logging(Redactor(TOKEN), stream)
    telegram = TelegramDouble()
    stop = asyncio.Event()
    settings = load_settings(environment(TELEGRAM_TOKEN=TOKEN, PORT=str(free_port())))
    task = asyncio.create_task(run(settings, stop, telegram))
    async with asyncio.timeout(3):
        while not any(name == "getUpdates" for name, _ in telegram.calls):
            await asyncio.sleep(0.005)

    stop.set()
    await task

    assert "modo telegram" in stream.getvalue()
    assert TOKEN not in stream.getvalue()


def test_missing_configuration_stops_the_start_without_values(monkeypatch, capsys):
    for name, value in environment(PORTAL_API_URL="", TELEGRAM_TOKEN=TOKEN).items():
        monkeypatch.setenv(name, value)

    assert entry_point.main() == 2

    captured = capsys.readouterr()
    assert "PORTAL_API_URL" in captured.err
    assert TOKEN not in captured.err


@pytest.mark.parametrize("app_env", ["staging", "prod"])
@pytest.mark.parametrize("token", ["", "   "])
def test_the_service_does_not_start_in_fake_mode_outside_development(app_env, token, monkeypatch, capsys):
    started = []

    async def serve(settings):
        started.append(settings)

    monkeypatch.setattr(entry_point, "_serve", serve)
    for name, value in environment(APP_ENV=app_env, TELEGRAM_TOKEN=token).items():
        monkeypatch.setenv(name, value)

    assert entry_point.main() == 2

    assert started == []
    assert capsys.readouterr().err.strip() == (
        f"Falta TELEGRAM_TOKEN: con APP_ENV={app_env} el bot no arranca. "
        "El modo falso solo se permite con APP_ENV local o dev."
    )


def free_port() -> int:
    import socket

    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return probe.getsockname()[1]
