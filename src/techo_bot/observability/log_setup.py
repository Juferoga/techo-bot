import json
import logging
import re
import sys
import traceback
from collections.abc import Iterable
from datetime import datetime
from typing import TextIO

from techo_bot.clock import BOGOTA
from techo_bot.observability.context import current_context

MASK = "[oculto]"
TELEGRAM_TOKEN_SHAPE = re.compile(r"\d{5,}:[A-Za-z0-9_-]{20,}")
SIGNATURE_SHAPE = re.compile(r"(?i)(x-amz-(?:signature|credential|security-token)=)[^&\s'\"]+")
QUIET_LOGGERS = ("httpx", "httpcore")
MINIMUM_SECRET_LENGTH = 6
FIELDS_ATTRIBUTE = "fields"


def log_fields(**fields: object) -> dict[str, dict[str, object]]:
    return {FIELDS_ATTRIBUTE: fields}


def stack_without_messages(error: BaseException) -> list[str]:
    return [
        f"{frame.filename}:{frame.lineno} {frame.name}"
        for frame in traceback.extract_tb(error.__traceback__)
    ]


class Redactor:
    def __init__(self, token: str = "", secrets: Iterable[str] = ()) -> None:
        values = {secret for secret in secrets if len(secret) >= MINIMUM_SECRET_LENGTH}
        if token:
            values.add(token)
        self._secrets = sorted(values, key=len, reverse=True)

    def redact(self, text: str) -> str:
        for secret in self._secrets:
            text = text.replace(secret, MASK)
        text = TELEGRAM_TOKEN_SHAPE.sub(MASK, text)
        return SIGNATURE_SHAPE.sub(lambda match: match.group(1) + MASK, text)


class JsonFormatter(logging.Formatter):
    def __init__(self, redactor: Redactor) -> None:
        super().__init__()
        self._redactor = redactor

    def format(self, record: logging.LogRecord) -> str:
        entry = {
            "time": datetime.fromtimestamp(record.created, BOGOTA).isoformat(timespec="milliseconds"),
            "level": record.levelname,
            "logger": record.name,
            "message": self._redactor.redact(record.getMessage()),
        }
        context = current_context()
        if context is not None:
            entry["requestId"] = context.request_id
        entry.update(getattr(record, FIELDS_ATTRIBUTE, {}))
        if record.exc_info:
            entry["exception"] = self._redactor.redact(self.formatException(record.exc_info))
        if record.stack_info:
            entry["stack"] = self._redactor.redact(self.formatStack(record.stack_info))
        return json.dumps(entry, ensure_ascii=False)


def configure_logging(redactor: Redactor, stream: TextIO | None = None) -> None:
    handler = logging.StreamHandler(stream or sys.stdout)
    handler.setFormatter(JsonFormatter(redactor))
    root = logging.getLogger()
    root.handlers = [handler]
    root.setLevel(logging.INFO)
    for name in QUIET_LOGGERS:
        logging.getLogger(name).setLevel(logging.WARNING)
    logging.captureWarnings(True)
    logging.raiseExceptions = False
