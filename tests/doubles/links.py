from datetime import datetime

from techo_bot.linking.repository import StorageError


class InMemoryLinkRepository:
    def __init__(self) -> None:
        self.codes: dict[str, dict] = {}
        self.chats: dict[str, int] = {}
        self.broken = False

    def _check(self) -> None:
        if self.broken:
            raise StorageError("ConnectionRefusedError")

    async def save_code(self, code: str, user_id: str, expires_at: datetime, now: datetime) -> bool:
        self._check()
        self.codes = {
            key: value
            for key, value in self.codes.items()
            if value["expires_at"] > now and not (value["user_id"] == user_id and value["used_at"] is None)
        }
        if code in self.codes:
            return False
        self.codes[code] = {"user_id": user_id, "expires_at": expires_at, "used_at": None}
        return True

    async def redeem_code(self, code: str, chat_id: int, now: datetime) -> str | None:
        self._check()
        entry = self.codes.get(code)
        if entry is None or entry["used_at"] is not None or entry["expires_at"] <= now:
            return None
        entry["used_at"] = now
        self.chats = {user: chat for user, chat in self.chats.items() if chat != chat_id}
        self.chats[entry["user_id"]] = chat_id
        return entry["user_id"]

    async def user_for_chat(self, chat_id: int) -> str | None:
        self._check()
        return next((user for user, chat in self.chats.items() if chat == chat_id), None)

    async def chat_for_user(self, user_id: str) -> int | None:
        self._check()
        return self.chats.get(user_id)
