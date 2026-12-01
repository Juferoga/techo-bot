import logging
from collections.abc import Callable, Sequence
from datetime import date
from typing import Any, TypeVar
from urllib.parse import quote

import aiohttp
from yarl import URL

from techo_bot.observability.context import current_context, new_context
from techo_bot.observability.metrics import Metrics
from techo_bot.portal.api import Balance, Lease, PortalRejected, PortalUnavailable

TIMEOUT = aiohttp.ClientTimeout(total=10)
UPLOAD_TIMEOUT = aiohttp.ClientTimeout(total=30)
UNAVAILABLE_CLIENT_STATUSES = (401, 408, 429)
Parsed = TypeVar("Parsed")

logger = logging.getLogger(__name__)


def create_session() -> aiohttp.ClientSession:
    return aiohttp.ClientSession(cookie_jar=aiohttp.DummyCookieJar())


class HttpPortalApi:
    def __init__(
        self, session: aiohttp.ClientSession, base_url: str, api_key: str, metrics: Metrics
    ) -> None:
        self._session = session
        self._base_url = base_url
        self._api_key = api_key
        self._metrics = metrics

    async def balance(self, user_id: str) -> Balance:
        return await self._call("balance", "GET", "/bot/balance", user_id, _balance)

    async def active_leases(self, user_id: str) -> Sequence[Lease]:
        return await self._call("leases", "GET", "/bot/leases", user_id, _leases)

    async def create_maintenance_request(
        self, user_id: str, lease_id: str, category: str, description: str
    ) -> str:
        body = {"leaseId": lease_id, "category": category, "description": description}
        return await self._call(
            "create_request", "POST", "/bot/maintenance-requests", user_id, _identifier, body
        )

    async def attach_photo(
        self, user_id: str, request_id: str, file_name: str, content_type: str, content: bytes
    ) -> None:
        ticket = {
            "requestId": request_id,
            "kind": "REPORT",
            "fileName": file_name,
            "contentType": content_type,
        }
        attachment_id, upload_url = await self._call(
            "create_upload", "POST", "/bot/uploads", user_id, _upload, ticket
        )
        await self._upload(upload_url, content_type, content)
        path = f"/bot/uploads/{quote(attachment_id, safe='')}/confirmation"
        await self._call(
            "confirm_upload", "POST", path, user_id, _identifier, {"requestId": request_id}
        )

    def _headers(self, user_id: str) -> dict[str, str]:
        context = current_context() or new_context()
        headers = {
            "X-Api-Key": self._api_key,
            "X-Client": "bot",
            "Remote-User": user_id,
            "X-Request-Id": context.request_id,
            "traceparent": context.child_traceparent(),
            "Accept": "application/json, application/problem+json",
        }
        if context.tracestate:
            headers["tracestate"] = context.tracestate
        return headers

    async def _call(
        self,
        operation: str,
        method: str,
        path: str,
        user_id: str,
        parse: Callable[[Any], Parsed],
        body: dict[str, str] | None = None,
    ) -> Parsed:
        try:
            async with self._session.request(
                method,
                self._base_url + path,
                headers=self._headers(user_id),
                json=body,
                timeout=TIMEOUT,
                allow_redirects=False,
            ) as response:
                self._check_status(operation, response.status)
                parsed = parse(await response.json(content_type=None))
        except (aiohttp.ClientError, TimeoutError) as error:
            raise self._unavailable(operation, type(error).__name__) from None
        except (ValueError, KeyError, TypeError, AttributeError):
            raise self._unavailable(operation, "InvalidResponse") from None
        self._metrics.portal_requests.labels(operation, "success").inc()
        return parsed

    async def _upload(self, upload_url: str, content_type: str, content: bytes) -> None:
        operation = "upload_file"
        if not upload_url.startswith(("http://", "https://")):
            raise self._unavailable(operation, "InvalidUploadUrl")
        try:
            async with self._session.put(
                URL(upload_url, encoded=True),
                data=content,
                headers={"Content-Type": content_type},
                timeout=UPLOAD_TIMEOUT,
                allow_redirects=False,
            ) as response:
                if not 200 <= response.status < 300:
                    raise self._unavailable(operation, str(response.status))
        except (aiohttp.ClientError, TimeoutError, ValueError) as error:
            raise self._unavailable(operation, type(error).__name__) from None
        self._metrics.portal_requests.labels(operation, "success").inc()

    def _check_status(self, operation: str, status: int) -> None:
        if 200 <= status < 300:
            return
        if 400 <= status < 500 and status not in UNAVAILABLE_CLIENT_STATUSES:
            self._metrics.portal_requests.labels(operation, "rejected").inc()
            logger.warning("portal-api rechazó %s con estado %s", operation, status)
            raise PortalRejected(status)
        raise self._unavailable(operation, str(status))

    def _unavailable(self, operation: str, reason: str) -> PortalUnavailable:
        self._metrics.portal_requests.labels(operation, "unavailable").inc()
        logger.warning("Falló %s: %s", operation, reason)
        return PortalUnavailable(reason)


def _text(value: Any) -> str:
    if not isinstance(value, str) or not value:
        raise TypeError("se esperaba texto")
    return value


def _amount(value: Any) -> int:
    if not isinstance(value, int) or isinstance(value, bool):
        raise TypeError("se esperaba un entero")
    return value


def _balance(body: Any) -> Balance:
    next_due_date = body.get("nextDueDate")
    return Balance(
        pending_amount=_amount(body["pendingAmount"]),
        overdue_amount=_amount(body["overdueAmount"]),
        open_invoices=_amount(body["openInvoices"]),
        next_due_date=date.fromisoformat(next_due_date) if next_due_date else None,
    )


def _leases(body: Any) -> list[Lease]:
    if not isinstance(body, list):
        raise TypeError("se esperaba una lista")
    return [
        Lease(_text(item["id"]), _text(item["unitCode"]), _text(item["buildingName"])) for item in body
    ]


def _identifier(body: Any) -> str:
    return _text(body["id"])


def _upload(body: Any) -> tuple[str, str]:
    return _text(body["attachmentId"]), _text(body["uploadUrl"])
