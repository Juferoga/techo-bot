import re
import secrets
import uuid
from collections.abc import Iterator, Sequence
from contextlib import contextmanager
from contextvars import ContextVar
from dataclasses import dataclass

REQUEST_ID_SHAPE = re.compile(r"[A-Za-z0-9._-]{1,128}")
TRACEPARENT_SHAPE = re.compile(r"([0-9a-f]{2})-([0-9a-f]{32})-([0-9a-f]{16})-([0-9a-f]{2})(-.*)?")
TRACESTATE_KEY = r"(?:[a-z][a-z0-9_\-*/]{0,255}|[a-z0-9][a-z0-9_\-*/]{0,240}@[a-z][a-z0-9_\-*/]{0,13})"
TRACESTATE_VALUE = r"[\x20-\x2b\x2d-\x3c\x3e-\x7e]{0,255}[\x21-\x2b\x2d-\x3c\x3e-\x7e]"
TRACESTATE_MEMBER = re.compile(f"({TRACESTATE_KEY})={TRACESTATE_VALUE}")
TRACESTATE_MAXIMUM_LENGTH = 512
TRACESTATE_MAXIMUM_MEMBERS = 32
SAMPLED = 0x01


@dataclass(frozen=True)
class RequestContext:
    request_id: str
    trace_id: str
    parent_id: str
    flags: int
    tracestate: str | None = None

    @property
    def traceparent(self) -> str:
        return f"00-{self.trace_id}-{self.parent_id}-{self.flags:02x}"

    def child_traceparent(self) -> str:
        return f"00-{self.trace_id}-{_random_hex(8)}-{self.flags:02x}"


_context: ContextVar[RequestContext | None] = ContextVar("request_context", default=None)


def _random_hex(size: int) -> str:
    while True:
        value = secrets.token_hex(size)
        if value.strip("0"):
            return value


def _parse_traceparent(value: str | None) -> tuple[str, str, int] | None:
    match = TRACEPARENT_SHAPE.fullmatch(value or "")
    if match is None:
        return None
    version, trace_id, parent_id, flags, rest = match.groups()
    if version == "ff" or (version == "00" and rest) or not trace_id.strip("0") or not parent_id.strip("0"):
        return None
    return trace_id, parent_id, int(flags, 16) & SAMPLED


def _parse_tracestate(values: Sequence[str]) -> str | None:
    members = [member.strip(" \t") for member in ",".join(values).split(",")]
    members = [member for member in members if member]
    joined = ",".join(members)
    if not members or len(members) > TRACESTATE_MAXIMUM_MEMBERS or len(joined) > TRACESTATE_MAXIMUM_LENGTH:
        return None
    matches = [TRACESTATE_MEMBER.fullmatch(member) for member in members]
    if not all(matches) or len({match.group(1) for match in matches}) != len(members):
        return None
    return joined


def new_context(
    request_id: str | None = None,
    traceparent: str | None = None,
    tracestate: Sequence[str] = (),
) -> RequestContext:
    if not request_id or not REQUEST_ID_SHAPE.fullmatch(request_id):
        request_id = str(uuid.uuid4())
    parsed = _parse_traceparent(traceparent)
    if parsed is None:
        return RequestContext(request_id, _random_hex(16), _random_hex(8), 0)
    trace_id, parent_id, flags = parsed
    return RequestContext(request_id, trace_id, parent_id, flags, _parse_tracestate(tracestate))


def current_context() -> RequestContext | None:
    return _context.get()


@contextmanager
def bound_context(context: RequestContext) -> Iterator[RequestContext]:
    token = _context.set(context)
    try:
        yield context
    finally:
        _context.reset(token)
