from datetime import datetime
from typing import Protocol


class StorageError(Exception):
    pass


class LinkRepository(Protocol):
    async def save_code(self, code: str, user_id: str, expires_at: datetime, now: datetime) -> bool: ...

    async def redeem_code(self, code: str, chat_id: int, now: datetime) -> str | None: ...

    async def user_for_chat(self, chat_id: int) -> str | None: ...

    async def chat_for_user(self, user_id: str) -> int | None: ...
