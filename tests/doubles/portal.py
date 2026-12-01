import asyncio
import re
import uuid

from aiohttp import web
from aiohttp.test_utils import TestServer
from multidict import CIMultiDict

API_KEY = "toy-api-key-for-tests"
CATEGORIES = {"PLUMBING", "ELECTRICAL", "APPLIANCE", "STRUCTURE", "OTHER"}
CONTENT_TYPES = {"image/jpeg", "image/png", "image/webp"}
SIGNED_QUERY = "X-Amz-Credential=toy%2F20261201&X-Amz-Signature=ab%2Fcd%3D"


def lease(number: int, user_id: str) -> dict:
    return {
        "id": str(uuid.uuid5(uuid.NAMESPACE_URL, f"lease-{number}")),
        "unitId": str(uuid.uuid5(uuid.NAMESPACE_URL, f"unit-{number}")),
        "unitCode": f"10{number}",
        "buildingName": f"Edificio de Prueba {number}",
        "tenantUserId": user_id,
        "ownerUserId": "propietario.demo",
        "rentAmount": 900000,
        "paymentDay": 5,
        "startDate": "2026-01-01",
        "endDate": "2027-01-01",
        "status": "ACTIVE",
        "version": 1,
    }


class PortalDouble:
    def __init__(self) -> None:
        self.leases = [lease(1, "inquilino.demo")]
        self.balance = {
            "tenantUserId": "inquilino.demo",
            "pendingAmount": 1250000,
            "overdueAmount": 0,
            "openInvoices": 1,
            "nextDueDate": "2026-12-05",
        }
        self.violations: list[str] = []
        self.calls: list[tuple[str, str]] = []
        self.headers: list[CIMultiDict[str]] = []
        self.requests: list[dict] = []
        self.attachments: dict[str, dict] = {}
        self.uploads: list[dict] = []
        self.failures: dict[str, list[int]] = {}
        self.upload_url_override: str | None = None
        self._server: TestServer | None = None

    @property
    def url(self) -> str:
        return str(self._server.make_url("")).rstrip("/")

    async def __aenter__(self):
        application = web.Application(middlewares=[self._middleware])
        application.router.add_get("/bot/balance", self._balance)
        application.router.add_get("/bot/leases", self._leases)
        application.router.add_post("/bot/maintenance-requests", self._create_request)
        application.router.add_post("/bot/uploads", self._create_upload)
        application.router.add_post("/bot/uploads/{attachment}/confirmation", self._confirm)
        application.router.add_put("/storage/maintenance/{attachment}", self._store)
        self._server = TestServer(application, host="127.0.0.1")
        await self._server.start_server()
        return self

    async def __aexit__(self, *exc_info):
        await self._server.close()

    def fail(self, route: str, *statuses: int) -> None:
        self.failures[route] = list(statuses)

    @web.middleware
    async def _middleware(self, request, handler):
        await asyncio.sleep(0)
        resource = request.match_info.route.resource
        route = resource.canonical if resource else request.path
        self.calls.append((request.method, route))
        if request.path.startswith("/bot/"):
            self.headers.append(CIMultiDict(request.headers))
            self._check_headers(request)
        if self.failures.get(route):
            status = self.failures[route].pop(0)
            body = {"type": "about:blank", "title": "Error", "status": status, "detail": "Fallo de prueba"}
            return web.json_response(body, status=status, content_type="application/problem+json")
        return await handler(request)

    def _check_headers(self, request) -> None:
        expected = {
            "X-Api-Key": re.escape(API_KEY),
            "X-Client": "bot",
            "Remote-User": r"[a-z.]+",
            "X-Request-Id": r"[A-Za-z0-9._-]{1,128}",
            "traceparent": r"00-[0-9a-f]{32}-[0-9a-f]{16}-0[01]",
        }
        for name, shape in expected.items():
            if not re.fullmatch(shape, request.headers.get(name, "")):
                self.violations.append(f"cabecera {name} en {request.path}")

    def _check_body(self, body: dict, keys: set[str], path: str) -> None:
        if set(body) != keys:
            self.violations.append(f"cuerpo de {path}: {sorted(body)}")

    async def _balance(self, request):
        return web.json_response(self.balance)

    async def _leases(self, request):
        user = request.headers["Remote-User"]
        return web.json_response([item for item in self.leases if item["tenantUserId"] == user])

    async def _create_request(self, request):
        body = await request.json()
        self._check_body(body, {"leaseId", "category", "description"}, request.path)
        if body.get("category") not in CATEGORIES or body.get("leaseId") not in {
            item["id"] for item in self.leases
        }:
            self.violations.append("solicitud con datos fuera del contrato")
        identifier = str(uuid.uuid4())
        self.requests.append({"id": identifier, "user": request.headers["Remote-User"], **body})
        detail = {"id": identifier, "status": "OPEN", "priority": "MEDIUM", "channel": "bot"}
        return web.json_response(detail, status=201)

    async def _create_upload(self, request):
        body = await request.json()
        self._check_body(body, {"requestId", "kind", "fileName", "contentType"}, request.path)
        if body.get("kind") != "REPORT" or body.get("contentType") not in CONTENT_TYPES:
            self.violations.append("carga con tipo fuera del contrato")
        identifier = str(uuid.uuid4())
        self.attachments[identifier] = {**body, "stored": False, "confirmed": False}
        url = self.upload_url_override or f"{self.url}/storage/maintenance/{identifier}?{SIGNED_QUERY}"
        ticket = {"attachmentId": identifier, "uploadUrl": url, "expiresAt": "2026-12-01T10:10:00-05:00"}
        return web.json_response(ticket, status=201)

    async def _store(self, request):
        identifier = request.match_info["attachment"]
        self.uploads.append(
            {
                "content": await request.read(),
                "headers": CIMultiDict(request.headers),
                "raw_path": request.raw_path,
            }
        )
        self.attachments[identifier]["stored"] = True
        return web.Response()

    async def _confirm(self, request):
        identifier = request.match_info["attachment"]
        body = await request.json()
        self._check_body(body, {"requestId"}, request.path)
        attachment = self.attachments[identifier]
        if body.get("requestId") != attachment["requestId"]:
            self.violations.append("confirmación de otra solicitud")
            return web.Response(status=404)
        if not attachment["stored"]:
            self.violations.append("confirmación sin archivo")
        attachment["confirmed"] = True
        result = {"id": identifier, "kind": "REPORT", "contentType": attachment["contentType"]}
        return web.json_response({**result, "url": f"{self.url}/storage/maintenance/{identifier}"})
