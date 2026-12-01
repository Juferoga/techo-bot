import logging

from techo_bot.conversation import texts
from techo_bot.conversation.drafts import Draft, DraftStore, Step
from techo_bot.conversation.messages import ChatTransport, IncomingMessage, TransportError
from techo_bot.portal.api import PortalApi, PortalError, PortalRejected, PortalUnavailable

MAXIMUM_PHOTOS = 5
MAXIMUM_DESCRIPTION_LENGTH = 2000
SUBMIT_WORD = "listo"
CANCEL_WORD = "cancelar"

logger = logging.getLogger(__name__)


def _choice(text: str, count: int) -> int | None:
    if text.isascii() and text.isdecimal() and len(text) <= 3 and 1 <= int(text) <= count:
        return int(text) - 1
    return None


class MaintenanceConversation:
    def __init__(self, portal: PortalApi, transport: ChatTransport, drafts: DraftStore) -> None:
        self._portal = portal
        self._transport = transport
        self._drafts = drafts

    async def start(self, chat_id: int, user_id: str) -> str:
        self._drafts.discard(chat_id)
        try:
            leases = await self._portal.active_leases(user_id)
        except PortalRejected:
            return texts.PORTAL_FORBIDDEN
        except PortalUnavailable:
            return texts.PORTAL_UNAVAILABLE
        if not leases:
            return texts.NO_ACTIVE_LEASES
        if len(leases) == 1:
            self._drafts.save(chat_id, Draft(user_id, Step.CATEGORY, leases, lease_id=leases[0].id))
            return texts.ask_category()
        self._drafts.save(chat_id, Draft(user_id, Step.LEASE, leases))
        return texts.ask_lease(leases)

    async def advance(self, message: IncomingMessage, draft: Draft) -> str:
        chat_id = message.chat_id
        text = (message.text or "").strip()
        if message.photo is None and text.casefold() == CANCEL_WORD:
            self._drafts.discard(chat_id)
            return texts.CANCELLED
        self._drafts.save(chat_id, draft)
        if draft.step is Step.PHOTOS:
            return await self._collect(message, text, draft)
        if message.photo is not None:
            return texts.UNEXPECTED_PHOTO
        if draft.step is Step.LEASE:
            return self._choose_lease(text, draft)
        if draft.step is Step.CATEGORY:
            return self._choose_category(text, draft)
        return self._describe(text, draft)

    def _choose_lease(self, text: str, draft: Draft) -> str:
        index = _choice(text, len(draft.leases))
        if index is None:
            return texts.ask_lease(draft.leases)
        draft.lease_id = draft.leases[index].id
        draft.step = Step.CATEGORY
        return texts.ask_category()

    def _choose_category(self, text: str, draft: Draft) -> str:
        index = _choice(text, len(texts.CATEGORIES))
        if index is None:
            return texts.ask_category()
        draft.category = texts.CATEGORIES[index][0]
        draft.step = Step.DESCRIPTION
        return texts.ASK_DESCRIPTION

    def _describe(self, text: str, draft: Draft) -> str:
        if not text or len(text) > MAXIMUM_DESCRIPTION_LENGTH:
            return texts.INVALID_DESCRIPTION.format(maximum=MAXIMUM_DESCRIPTION_LENGTH)
        draft.description = text
        draft.step = Step.PHOTOS
        return texts.ASK_PHOTOS.format(maximum=MAXIMUM_PHOTOS)

    async def _collect(self, message: IncomingMessage, text: str, draft: Draft) -> str:
        if message.photo is not None:
            if len(draft.photos) >= MAXIMUM_PHOTOS:
                return texts.TOO_MANY_PHOTOS.format(maximum=MAXIMUM_PHOTOS)
            draft.photos.append(message.photo)
            return texts.PHOTO_RECEIVED.format(count=len(draft.photos), maximum=MAXIMUM_PHOTOS)
        if text.casefold() != SUBMIT_WORD:
            return texts.PHOTOS_HINT
        return await self._submit(message.chat_id, draft)

    async def _submit(self, chat_id: int, draft: Draft) -> str:
        try:
            request_id = await self._portal.create_maintenance_request(
                draft.user_id, draft.lease_id, draft.category, draft.description
            )
        except PortalRejected:
            self._drafts.discard(chat_id)
            return texts.REQUEST_REJECTED
        except PortalUnavailable:
            return texts.REQUEST_UNCONFIRMED
        self._drafts.discard(chat_id)
        if not draft.photos:
            return texts.REQUEST_CREATED
        attached = await self._attach_photos(request_id, draft)
        if attached == len(draft.photos):
            detail = texts.PHOTOS_ATTACHED.format(attached=attached)
        else:
            detail = texts.PHOTOS_MISSING.format(attached=attached, total=len(draft.photos))
        return f"{texts.REQUEST_CREATED} {detail}"

    async def _attach_photos(self, request_id: str, draft: Draft) -> int:
        attached = 0
        for photo in draft.photos:
            try:
                content = await self._transport.fetch_photo(photo)
                await self._portal.attach_photo(
                    draft.user_id, request_id, photo.file_name, photo.content_type, content
                )
                attached += 1
            except (TransportError, PortalError) as error:
                logger.warning("No se pudo adjuntar una foto: %s", type(error).__name__)
        return attached
