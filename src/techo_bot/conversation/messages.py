from dataclasses import dataclass
from typing import Protocol


@dataclass(frozen=True)
class PhotoRef:
    reference: str
    file_name: str
    content_type: str


@dataclass(frozen=True)
class IncomingMessage:
    chat_id: int
    text: str | None = None
    photo: PhotoRef | None = None


class TransportError(Exception):
    pass


class ChatUnreachable(TransportError):
    pass


class ChatTransport(Protocol):
    async def send_text(self, chat_id: int, text: str) -> None: ...

    async def fetch_photo(self, photo: PhotoRef) -> bytes: ...
