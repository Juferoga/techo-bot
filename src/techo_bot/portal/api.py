from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from typing import Protocol


@dataclass(frozen=True)
class Balance:
    pending_amount: int
    overdue_amount: int
    open_invoices: int
    next_due_date: date | None = None


@dataclass(frozen=True)
class Lease:
    id: str
    unit_code: str
    building_name: str


class PortalError(Exception):
    pass


class PortalRejected(PortalError):
    def __init__(self, status: int) -> None:
        super().__init__(f"portal-api respondió {status}")
        self.status = status


class PortalUnavailable(PortalError):
    pass


class PortalApi(Protocol):
    async def balance(self, user_id: str) -> Balance: ...

    async def active_leases(self, user_id: str) -> Sequence[Lease]: ...

    async def create_maintenance_request(
        self, user_id: str, lease_id: str, category: str, description: str
    ) -> str: ...

    async def attach_photo(
        self, user_id: str, request_id: str, file_name: str, content_type: str, content: bytes
    ) -> None: ...
