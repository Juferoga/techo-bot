from collections import deque
from dataclasses import dataclass
from datetime import datetime
from pathlib import PurePosixPath

from techo_bot.clock import Clock
from techo_bot.conversation.messages import PhotoRef
from techo_bot.transports.test_image import generate_test_png

OUTBOX_LIMIT = 500


@dataclass(frozen=True)
class SentMessage:
    chat_id: int
    text: str
    sent_at: datetime


def fake_photo(file_name: str) -> PhotoRef:
    stem = PurePosixPath(file_name).stem or "foto"
    return PhotoRef("test-image", f"{stem}.png", "image/png")


class FakeTransport:
    def __init__(self, clock: Clock) -> None:
        self._clock = clock
        self._outbox: deque[SentMessage] = deque(maxlen=OUTBOX_LIMIT)

    @property
    def outbox(self) -> list[SentMessage]:
        return list(self._outbox)

    async def send_text(self, chat_id: int, text: str) -> None:
        self._outbox.append(SentMessage(chat_id, text, self._clock()))

    async def fetch_photo(self, photo: PhotoRef) -> bytes:
        return generate_test_png()
