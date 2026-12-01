from collections import deque
from datetime import datetime, timedelta

from techo_bot.clock import Clock

MAXIMUM_FAILURES = 5
FAILURE_WINDOW = timedelta(minutes=15)


class FailedAttemptLimiter:
    def __init__(self, clock: Clock) -> None:
        self._clock = clock
        self._failures: dict[int, deque[datetime]] = {}

    def retry_after(self, chat_id: int) -> timedelta | None:
        now = self._clock()
        self._forget_expired(now)
        failures = self._failures.get(chat_id)
        if failures is None or len(failures) < MAXIMUM_FAILURES:
            return None
        return failures[0] + FAILURE_WINDOW - now

    def record_failure(self, chat_id: int) -> None:
        self._failures.setdefault(chat_id, deque(maxlen=MAXIMUM_FAILURES)).append(self._clock())

    def _forget_expired(self, now: datetime) -> None:
        for chat_id, failures in list(self._failures.items()):
            while failures and failures[0] + FAILURE_WINDOW <= now:
                failures.popleft()
            if not failures:
                del self._failures[chat_id]
