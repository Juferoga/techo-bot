import pytest

from techo_bot.linking import codes
from techo_bot.linking import service as service_module
from techo_bot.linking.repository import StorageError
from techo_bot.linking.service import LinkResult, LinkService
from techo_bot.observability.metrics import Metrics
from tests.doubles.clock import ManualClock
from tests.doubles.links import InMemoryLinkRepository


def make_service():
    clock = ManualClock()
    return LinkService(InMemoryLinkRepository(), clock, Metrics("fake")), clock


def test_codes_come_from_the_cryptographic_generator_without_ambiguous_characters(monkeypatch):
    assert not set("0O1IL") & set(codes.ALPHABET)
    generated = {codes.generate_code() for _ in range(200)}
    assert len(generated) == 200
    assert all(len(code) == 6 and set(code) <= set(codes.ALPHABET) for code in generated)

    monkeypatch.setattr(codes.secrets, "choice", lambda alphabet: alphabet[-1])
    assert codes.generate_code() == "ZZZZZZ"


async def test_a_code_links_once_and_ignores_case():
    service, _ = make_service()
    issued = await service.issue_code("inquilino.demo")

    first = await service.link_chat(10, f" {issued.code.lower()} ")
    second = await service.link_chat(20, issued.code)

    assert (first.result, second.result) == (LinkResult.LINKED, LinkResult.INVALID)
    assert await service.user_for_chat(10) == "inquilino.demo"


@pytest.mark.parametrize(
    ("seconds", "expected"), [(599, LinkResult.LINKED), (600, LinkResult.INVALID)]
)
async def test_a_code_expires_after_ten_minutes(seconds, expected):
    service, clock = make_service()
    issued = await service.issue_code("inquilino.demo")
    assert (issued.expires_at - clock.now).total_seconds() == 600

    clock.advance(seconds=seconds)

    assert (await service.link_chat(10, issued.code)).result is expected


async def test_a_new_code_replaces_the_previous_one():
    service, _ = make_service()
    old = await service.issue_code("inquilino.demo")
    new = await service.issue_code("inquilino.demo")

    assert (await service.link_chat(10, old.code)).result is LinkResult.INVALID
    assert (await service.link_chat(10, new.code)).result is LinkResult.LINKED


async def test_five_failures_block_only_that_chat_until_the_window_passes():
    service, clock = make_service()
    for attempt in ["AAAAAA", "mal", "BBBBBB", "000000", "CCCCCC"]:
        assert (await service.link_chat(10, attempt)).result is LinkResult.INVALID
    issued = await service.issue_code("inquilino.demo")

    blocked = await service.link_chat(10, issued.code)

    assert blocked.result is LinkResult.BLOCKED
    assert blocked.retry_after.total_seconds() == 900
    assert (await service.link_chat(20, "DDDDDD")).result is LinkResult.INVALID
    clock.advance(minutes=15)
    fresh = await service.issue_code("inquilino.demo")
    assert (await service.link_chat(10, fresh.code)).result is LinkResult.LINKED


async def test_a_successful_link_does_not_reset_the_failure_count():
    service, _ = make_service()
    for _ in range(4):
        await service.link_chat(10, "AAAAAA")
    own = await service.issue_code("propietario.demo")
    await service.link_chat(10, own.code)

    await service.link_chat(10, "AAAAAA")

    assert (await service.link_chat(10, "AAAAAA")).result is LinkResult.BLOCKED


async def test_code_collisions_are_retried_a_limited_number_of_times(monkeypatch):
    service, _ = make_service()
    values = iter(["AAAAAA", "AAAAAA", "BBBBBB"])
    monkeypatch.setattr(service_module, "generate_code", lambda: next(values))
    await service.issue_code("inquilino.demo")
    await service.link_chat(10, "AAAAAA")

    assert (await service.issue_code("propietario.demo")).code == "BBBBBB"

    monkeypatch.setattr(service_module, "generate_code", lambda: "BBBBBB")
    with pytest.raises(StorageError):
        await service.issue_code("tecnico.demo")
