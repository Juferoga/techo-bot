from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum

from techo_bot.clock import Clock
from techo_bot.conversation.messages import PhotoRef
from techo_bot.portal.api import Lease

IDLE_LIFETIME = timedelta(minutes=30)


class Step(Enum):
    LEASE = "lease"
    CATEGORY = "category"
    DESCRIPTION = "description"
    PHOTOS = "photos"


@dataclass
class Draft:
    user_id: str
    step: Step
    leases: Sequence[Lease]
    lease_id: str = ""
    category: str = ""
    description: str = ""
    photos: list[PhotoRef] = field(default_factory=list)


class DraftStore:
    def __init__(self, clock: Clock) -> None:
        self._clock = clock
        self._entries: dict[int, tuple[Draft, datetime]] = {}

    def get(self, chat_id: int) -> Draft | None:
        self._forget_idle()
        entry = self._entries.get(chat_id)
        return entry[0] if entry else None

    def save(self, chat_id: int, draft: Draft) -> None:
        self._entries[chat_id] = (draft, self._clock())

    def discard(self, chat_id: int) -> bool:
        return self._entries.pop(chat_id, None) is not None

    def _forget_idle(self) -> None:
        limit = self._clock() - IDLE_LIFETIME
        for chat_id, (_, touched_at) in list(self._entries.items()):
            if touched_at <= limit:
                del self._entries[chat_id]
