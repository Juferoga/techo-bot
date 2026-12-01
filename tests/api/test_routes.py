import re
from datetime import datetime

import pytest

from techo_bot.linking.codes import ALPHABET
from tests.doubles.telegram import TOKEN
from tests.support import CHAT, KEY, USER, running_bot


async def test_health_and_metrics_are_public():
    async with running_bot() as bot:
        health = await bot.client.get("/health")
        await bot.client.get("/no-existe/123")
        metrics = await (await bot.client.get("/metrics")).text()

        assert (health.status, await health.json()) == (200, {"status": "UP"})
        assert 'bot_http_requests_total{method="GET",route="/health",status="200"} 1.0' in metrics
        assert 'route="unmatched",status="404"' in metrics
        assert "no-existe" not in metrics
        assert 'bot_mode_info{mode="fake"} 1.0' in metrics


@pytest.mark.parametrize("mode", ["fake", "telegram"])
@pytest.mark.parametrize(("method", "path"), [("GET", "/error"), ("POST", "/error"), ("GET", "/health/otra")])
async def test_unknown_routes_answer_404_as_a_problem(mode, method, path):
    async with running_bot(mode) as bot:
        response = await bot.client.request(method, path)
        body = await response.json()

        assert (response.status, response.content_type) == (404, "application/problem+json")
        assert (body["status"], body["code"], body["instance"]) == (404, "NOT_FOUND", path)


async def test_link_code_is_created_with_its_expiry():
    async with running_bot() as bot:
        response = await bot.client.post("/link-codes", json={"userId": USER}, headers=KEY)
        body = await response.json()

        assert response.status == 201
        assert response.headers["Cache-Control"] == "no-store"
        assert re.fullmatch(f"[{ALPHABET}]{{6}}", body["code"])
        assert datetime.fromisoformat(body["expiresAt"]) == datetime.fromisoformat(
            "2026-12-01T10:10:00-05:00"
        )


@pytest.mark.parametrize("path", ["/link-codes", "/messages"])
@pytest.mark.parametrize("headers", [{}, {"X-Api-Key": "otra-llave"}])
async def test_service_routes_require_the_api_key(path, headers):
    async with running_bot() as bot:
        response = await bot.client.post(path, json={"userId": USER, "text": "hola"}, headers=headers)
        body = await response.json()

        assert response.status == 401
        assert response.content_type == "application/problem+json"
        assert (body["code"], body["title"], body["instance"]) == ("UNAUTHENTICATED", "No autorizado", path)
        assert body["requestId"] == response.headers["X-Request-Id"]
        assert bot.repository.codes == {}


@pytest.mark.parametrize(
    ("path", "body", "field"),
    [
        ("/link-codes", {}, "userId"),
        ("/link-codes", {"userId": "a,b"}, "userId"),
        ("/messages", {"userId": USER, "text": "  "}, "text"),
        ("/messages", {"userId": USER, "text": "x" * 4097}, "text"),
        ("/fake/updates", {"chatId": "1", "text": "hola"}, "chatId"),
        ("/fake/updates", {"chatId": True, "text": "hola"}, "chatId"),
        ("/fake/updates", {"chatId": 2**63, "text": "hola"}, "chatId"),
        ("/fake/updates", {"chatId": 1}, "text"),
    ],
)
async def test_invalid_fields_are_reported(path, body, field):
    async with running_bot() as bot:
        response = await bot.client.post(path, json=body, headers=KEY)
        problem = await response.json()

        assert (response.status, problem["code"]) == (400, "VALIDATION_ERROR")
        assert [error["field"] for error in problem["errors"]] == [field]


@pytest.mark.parametrize(
    ("data", "content_type"),
    [("{", "application/json"), ("[1]", "application/json"), ('{"userId": "a"}', "text/plain")],
)
async def test_bodies_must_be_json_objects(data, content_type):
    async with running_bot() as bot:
        response = await bot.client.post(
            "/link-codes", data=data, headers={**KEY, "Content-Type": content_type}
        )

        assert (response.status, (await response.json())["code"]) == (400, "VALIDATION_ERROR")


async def test_framework_errors_use_the_problem_format_and_keep_a_valid_request_id():
    async with running_bot() as bot:
        wrong_method = await bot.client.get("/messages", headers={"X-Request-Id": "abc-1"})
        too_large = await bot.client.post("/messages", json={"text": "x" * 70_000}, headers=KEY)
        replaced = await bot.client.get("/health", headers={"X-Request-Id": "con espacios"})

        assert (wrong_method.status, wrong_method.headers["Allow"]) == (405, "POST")
        assert (await wrong_method.json())["requestId"] == "abc-1"
        assert (too_large.status, (await too_large.json())["code"]) == (413, "PAYLOAD_TOO_LARGE")
        assert replaced.headers["X-Request-Id"] != "con espacios"


async def test_messages_reach_only_linked_users():
    async with running_bot() as bot:
        unlinked = await bot.client.post("/messages", json={"userId": USER, "text": "Aviso"}, headers=KEY)
        await bot.link()
        linked = await bot.client.post("/messages", json={"userId": USER, "text": "Aviso"}, headers=KEY)
        outbox = (await (await bot.client.get("/fake/outbox")).json())["messages"]

        assert await unlinked.json() == {"delivered": False}
        assert await linked.json() == {"delivered": True}
        assert (outbox[-1]["chatId"], outbox[-1]["text"]) == (CHAT, "Aviso")
        assert [message["text"] for message in outbox].count("Aviso") == 1
        assert datetime.fromisoformat(outbox[-1]["sentAt"]).utcoffset().total_seconds() == -18000


@pytest.mark.parametrize(
    ("failure", "status", "delivered"),
    [
        (None, 200, True),
        ((403, "Forbidden: bot was blocked by the user"), 200, False),
        ((400, "Bad Request: chat not found"), 200, False),
        ((500, "Internal Server Error"), 502, None),
    ],
)
async def test_telegram_delivery_results(failure, status, delivered):
    async with running_bot("telegram") as bot:
        await bot.link()
        if failure:
            bot.telegram.failures["sendMessage"] = failure

        response = await bot.client.post("/messages", json={"userId": USER, "text": "Aviso"}, headers=KEY)
        body = await response.json()

        assert response.status == status
        assert body.get("delivered") == delivered
        assert TOKEN not in str(body)


@pytest.mark.parametrize(("method", "path"), [("POST", "/fake/updates"), ("GET", "/fake/outbox")])
async def test_fake_endpoints_do_not_exist_in_telegram_mode(method, path):
    async with running_bot("telegram") as bot:
        response = await bot.client.request(method, path, json={"chatId": 1, "text": "/ayuda"})

        assert (response.status, (await response.json())["code"]) == (404, "NOT_FOUND")
        assert bot.telegram.sent == []


async def test_database_failures_answer_503_without_details():
    async with running_bot() as bot:
        bot.repository.broken = True

        response = await bot.client.post("/link-codes", json={"userId": USER}, headers=KEY)
        body = await response.json()

        assert (response.status, body["code"]) == (503, "UPSTREAM_ERROR")
        assert "ConnectionRefusedError" not in str(body)


async def test_unexpected_failures_answer_500_without_details(monkeypatch):
    async with running_bot() as bot:

        async def explode(user_id):
            raise RuntimeError("detalle interno")

        monkeypatch.setattr(bot.repository, "chat_for_user", explode)
        response = await bot.client.post("/messages", json={"userId": USER, "text": "a"}, headers=KEY)
        body = await response.json()

        assert (response.status, body["code"]) == (500, "INTERNAL_ERROR")
        assert "detalle interno" not in str(body)
