import asyncio
import json

from telegram.request import BaseRequest

TOKEN = "123456789:" + "t" * 35
PHOTO_BYTES = b"\xff\xd8\xff-toy-jpeg"


class TelegramDouble(BaseRequest):
    def __init__(self) -> None:
        self.sent: list[tuple[int, str]] = []
        self.calls: list[tuple[str, dict]] = []
        self.failures: dict[str, tuple[int, str]] = {}
        self._pending: list[dict] = []
        self._next_update = 1

    @property
    def read_timeout(self) -> float:
        return 1.0

    async def initialize(self) -> None:
        return None

    async def shutdown(self) -> None:
        return None

    def receive(self, chat_id: int, chat_type: str = "private", **content) -> None:
        identifier = self._next_update
        self._next_update += 1
        message = {
            "message_id": identifier,
            "date": 1796137200,
            "chat": {"id": chat_id, "type": chat_type},
            "from": {"id": abs(chat_id), "is_bot": False, "first_name": "Demo"},
            **content,
        }
        self._pending.append({"update_id": identifier, "message": message})

    async def do_request(self, url, method, request_data=None, **timeouts) -> tuple[int, bytes]:
        if "/file/bot" in url:
            self.calls.append(("download", {}))
            return 200, PHOTO_BYTES
        name = url.rsplit("/", 1)[1]
        parameters = request_data.parameters if request_data else {}
        self.calls.append((name, parameters))
        if name in self.failures:
            status, description = self.failures[name]
            return status, json.dumps({"ok": False, "error_code": status, "description": description}).encode()
        return 200, json.dumps({"ok": True, "result": await self._result(name, parameters)}).encode()

    async def _result(self, name: str, parameters: dict):
        if name == "getMe":
            return {"id": 1, "is_bot": True, "first_name": "Techo", "username": "techo_demo_bot"}
        if name == "getUpdates":
            if not self._pending:
                await asyncio.sleep(0.005)
            pending, self._pending = self._pending, []
            return pending
        if name == "sendMessage":
            self.sent.append((int(parameters["chat_id"]), parameters["text"]))
            return {
                "message_id": len(self.sent),
                "date": 1796137200,
                "chat": {"id": int(parameters["chat_id"]), "type": "private"},
                "text": parameters["text"],
            }
        if name == "getFile":
            return {
                "file_id": parameters["file_id"],
                "file_unique_id": "unique",
                "file_path": "photos/file_1.jpg",
            }
        return True
