from dataclasses import dataclass
from datetime import datetime, timedelta
from enum import Enum

from techo_bot.clock import Clock
from techo_bot.linking.attempts import FailedAttemptLimiter
from techo_bot.linking.codes import CODE_LIFETIME, generate_code, normalize_code
from techo_bot.linking.repository import LinkRepository, StorageError
from techo_bot.observability.metrics import Metrics

CODE_GENERATION_ATTEMPTS = 5


@dataclass(frozen=True)
class IssuedCode:
    code: str
    expires_at: datetime


class LinkResult(Enum):
    LINKED = "linked"
    INVALID = "invalid"
    BLOCKED = "blocked"


@dataclass(frozen=True)
class LinkOutcome:
    result: LinkResult
    retry_after: timedelta | None = None


class LinkService:
    def __init__(self, repository: LinkRepository, clock: Clock, metrics: Metrics) -> None:
        self._repository = repository
        self._clock = clock
        self._metrics = metrics
        self._limiter = FailedAttemptLimiter(clock)

    async def issue_code(self, user_id: str) -> IssuedCode:
        for _ in range(CODE_GENERATION_ATTEMPTS):
            now = self._clock()
            issued = IssuedCode(generate_code(), now + CODE_LIFETIME)
            if await self._repository.save_code(issued.code, user_id, issued.expires_at, now):
                return issued
        raise StorageError("CodeCollision")

    async def link_chat(self, chat_id: int, text: str) -> LinkOutcome:
        outcome = await self._attempt(chat_id, text)
        self._metrics.link_attempts.labels(outcome.result.value).inc()
        return outcome

    async def _attempt(self, chat_id: int, text: str) -> LinkOutcome:
        retry_after = self._limiter.retry_after(chat_id)
        if retry_after is not None:
            return LinkOutcome(LinkResult.BLOCKED, retry_after)
        code = normalize_code(text)
        if code is not None and await self._repository.redeem_code(code, chat_id, self._clock()):
            return LinkOutcome(LinkResult.LINKED)
        self._limiter.record_failure(chat_id)
        return LinkOutcome(LinkResult.INVALID)

    async def user_for_chat(self, chat_id: int) -> str | None:
        return await self._repository.user_for_chat(chat_id)

    async def chat_for_user(self, user_id: str) -> int | None:
        return await self._repository.chat_for_user(user_id)
