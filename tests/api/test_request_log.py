import asyncio
import io
import json
import logging
import socket
from contextlib import asynccontextmanager

import aiohttp

from techo_bot.app import run
from techo_bot.config import load_settings
from techo_bot.observability.log_setup import JsonFormatter, Redactor, configure_logging
from tests.support import KEY, running_bot
from tests.support_environment import environment

PERSONAL_VALUES = ("987654321", "inquilino.demo", "texto privado", "valor-de-cabecera", "55501")


@asynccontextmanager
async def served_bot():
    stream = io.StringIO()
    configure_logging(Redactor(), stream)
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    stop = asyncio.Event()
    settings = load_settings(environment(PORT=str(port), DB_HOST="127.0.0.1", DB_PORT="1"))
    task = asyncio.create_task(run(settings, stop))
    async with aiohttp.ClientSession(f"http://127.0.0.1:{port}") as session:
        async with asyncio.timeout(3):
            while "Bot escuchando" not in stream.getvalue():
                await asyncio.sleep(0.005)
        stream.seek(0)
        stream.truncate()
        try:
            yield session, stream
        finally:
            stop.set()
            await task


def entries(stream):
    return [json.loads(line) for line in stream.getvalue().splitlines()]


async def test_each_request_writes_one_line_with_its_fields_and_no_personal_data(restore_logging):
    headers = {"X-Request-Id": "peticion-1", "User-Agent": "valor-de-cabecera"}
    async with served_bot() as (session, stream):
        update = {"chatId": 987654321, "text": "/ayuda texto privado"}
        await session.post("/fake/updates", json=update, headers=headers)
        await session.get("/error?userId=inquilino.demo", headers=headers)
        await session.get("/usuarios/55501", headers=headers)

        lines = entries(stream)

    assert [(line["method"], line["route"], line["status"]) for line in lines] == [
        ("POST", "/fake/updates", 200),
        ("GET", "unmatched", 404),
        ("GET", "unmatched", 404),
    ]
    for line in lines:
        assert set(line) == {
            "time", "level", "logger", "message", "requestId", "method", "route", "status", "durationMs",
        }
        assert line["requestId"] == "peticion-1"
        assert isinstance(line["durationMs"], float) and 0 <= line["durationMs"] < 5000
    for line in lines:
        text = " ".join(str(value) for key, value in line.items() if key not in ("time", "durationMs"))
        assert not [value for value in PERSONAL_VALUES if value in text]


async def test_health_and_metrics_leave_no_log_line(restore_logging):
    async with served_bot() as (session, stream):
        for path in ("/health", "/metrics"):
            async with session.get(path) as response:
                assert response.status == 200

        assert stream.getvalue() == ""


async def test_unexpected_errors_are_logged_without_their_message(monkeypatch, restore_logging):
    async with running_bot() as bot:

        async def explode(value):
            raise RuntimeError(f"fallo del chat 987654321 de inquilino.demo: {value}")

        monkeypatch.setattr(bot.repository, "chat_for_user", explode)
        monkeypatch.setattr(bot.repository, "user_for_chat", explode)
        stream = io.StringIO()
        handler = logging.StreamHandler(stream)
        handler.setFormatter(JsonFormatter(Redactor()))
        logger = logging.getLogger("techo_bot")
        logger.addHandler(handler)
        logger.setLevel(logging.INFO)
        try:
            await bot.client.post("/messages", json={"userId": "inquilino.demo", "text": "a"}, headers=KEY)
            await bot.say("/saldo", 987654321)
        finally:
            logger.removeHandler(handler)
            logger.setLevel(logging.NOTSET)

    errors = [line for line in entries(stream) if line["level"] == "ERROR"]
    assert [line["message"].rsplit(" ", 1)[1] for line in errors] == ["RuntimeError", "RuntimeError"]
    assert all(line["stack"] and "exception" not in line for line in errors)
    assert "987654321" not in stream.getvalue()
    assert "inquilino.demo" not in stream.getvalue()
