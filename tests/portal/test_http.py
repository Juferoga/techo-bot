from contextlib import asynccontextmanager

import pytest

from techo_bot.observability.context import bound_context, new_context
from techo_bot.observability.metrics import Metrics
from techo_bot.portal.api import PortalRejected, PortalUnavailable
from techo_bot.portal.http import HttpPortalApi, create_session
from tests.doubles.portal import API_KEY, PortalDouble

TRACE_ID = "4bf92f3577b34da6a3ce929d0e0e4736"


@asynccontextmanager
async def portal_client(base_url=None):
    async with PortalDouble() as portal, create_session() as session:
        yield portal, HttpPortalApi(session, base_url or portal.url, API_KEY, Metrics("fake"))


async def test_calls_carry_identity_and_continue_the_trace():
    context = new_context("peticion-1", f"00-{TRACE_ID}-00f067aa0ba902b7-01", ["vendor=value"])
    async with portal_client() as (portal, api):
        with bound_context(context):
            leases = await api.active_leases("inquilino.demo")

        headers = portal.headers[0]
        assert portal.violations == []
        assert leases[0].unit_code == "101"
        assert headers["X-Request-Id"] == "peticion-1"
        assert headers["traceparent"].split("-")[1] == TRACE_ID
        assert headers["traceparent"].split("-")[2] != "00f067aa0ba902b7"
        assert headers["tracestate"] == "vendor=value"


@pytest.mark.parametrize(
    ("status", "error"),
    [
        (403, PortalRejected),
        (404, PortalRejected),
        (422, PortalRejected),
        (401, PortalUnavailable),
        (429, PortalUnavailable),
        (500, PortalUnavailable),
        (302, PortalUnavailable),
    ],
)
async def test_error_statuses_tell_rejections_from_outages(status, error):
    async with portal_client() as (portal, api):
        portal.fail("/bot/balance", status)

        with pytest.raises(error):
            await api.balance("inquilino.demo")


async def test_a_response_outside_the_contract_is_an_outage():
    async with portal_client() as (portal, api):
        portal.balance = {"pendingAmount": "mucho"}

        with pytest.raises(PortalUnavailable):
            await api.balance("inquilino.demo")


async def test_a_balance_without_next_due_date_is_valid():
    async with portal_client() as (portal, api):
        del portal.balance["nextDueDate"]

        assert (await api.balance("inquilino.demo")).next_due_date is None


async def test_an_unreachable_portal_is_an_outage():
    async with portal_client("http://127.0.0.1:1") as (_, api):
        with pytest.raises(PortalUnavailable):
            await api.balance("inquilino.demo")


async def test_only_web_addresses_are_accepted_for_uploads():
    async with portal_client() as (portal, api):
        portal.upload_url_override = "file:///tmp/foto"

        with pytest.raises(PortalUnavailable):
            await api.attach_photo("inquilino.demo", "solicitud", "a.png", "image/png", b"x")

        assert portal.uploads == []
