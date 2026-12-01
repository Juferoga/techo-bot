from techo_bot.conversation import texts
from techo_bot.conversation.drafts import DraftStore
from techo_bot.conversation.maintenance import MaintenanceConversation
from techo_bot.conversation.messages import IncomingMessage
from techo_bot.linking.service import LinkResult, LinkService
from techo_bot.observability.metrics import Metrics
from techo_bot.portal.api import PortalApi, PortalRejected, PortalUnavailable

COMMANDS = ("start", "vincular", "saldo", "solicitud", "ayuda")


def parse_command(text: str) -> tuple[str, str] | None:
    if not text.startswith("/"):
        return None
    head, *rest = text.split(maxsplit=1)
    name = head[1:].split("@", 1)[0].lower()
    return name, rest[0].strip() if rest else ""


class BotConversation:
    def __init__(
        self,
        links: LinkService,
        portal: PortalApi,
        maintenance: MaintenanceConversation,
        drafts: DraftStore,
        metrics: Metrics,
    ) -> None:
        self._links = links
        self._portal = portal
        self._maintenance = maintenance
        self._drafts = drafts
        self._metrics = metrics

    async def reply(self, message: IncomingMessage) -> str:
        command = None if message.photo else parse_command((message.text or "").strip())
        if command is None:
            self._metrics.updates.labels("photo" if message.photo else "text").inc()
            return await self._continue(message)
        name, argument = command
        self._metrics.updates.labels(name if name in COMMANDS else "unknown").inc()
        return await self._run(message.chat_id, name, argument)

    async def _run(self, chat_id: int, name: str, argument: str) -> str:
        if name == "start":
            self._drafts.discard(chat_id)
            return texts.WELCOME
        if name == "ayuda":
            return texts.HELP
        if name == "vincular":
            return await self._link(chat_id, argument)
        if name not in ("saldo", "solicitud"):
            return texts.UNKNOWN_COMMAND
        user_id = await self._links.user_for_chat(chat_id)
        if user_id is None:
            self._drafts.discard(chat_id)
            return texts.NOT_LINKED
        if name == "saldo":
            return await self._balance(user_id)
        return await self._maintenance.start(chat_id, user_id)

    async def _link(self, chat_id: int, argument: str) -> str:
        if not argument:
            return texts.LINK_USAGE
        outcome = await self._links.link_chat(chat_id, argument)
        if outcome.result is LinkResult.BLOCKED:
            return texts.blocked(outcome.retry_after)
        if outcome.result is LinkResult.INVALID:
            return texts.INVALID_CODE
        self._drafts.discard(chat_id)
        return texts.LINKED

    async def _balance(self, user_id: str) -> str:
        try:
            return texts.balance(await self._portal.balance(user_id))
        except PortalRejected:
            return texts.PORTAL_FORBIDDEN
        except PortalUnavailable:
            return texts.PORTAL_UNAVAILABLE

    async def _continue(self, message: IncomingMessage) -> str:
        draft = self._drafts.get(message.chat_id)
        if draft is None:
            return texts.NOTHING_IN_PROGRESS
        if await self._links.user_for_chat(message.chat_id) != draft.user_id:
            self._drafts.discard(message.chat_id)
            return texts.LINK_CHANGED
        return await self._maintenance.advance(message, draft)
