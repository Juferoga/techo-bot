import hmac
import json
import re
from typing import Any

from aiohttp import web

from techo_bot.api.problems import ApiError

USER_ID_SHAPE = re.compile(r"[\x21-\x2b\x2d-\x7e]{1,128}")


def _encoded(value: str) -> bytes:
    return value.encode("utf-8", "surrogateescape")


def require_api_key(request: web.Request, api_key: str) -> None:
    received = request.headers.get("X-Api-Key", "")
    if not hmac.compare_digest(_encoded(received), _encoded(api_key)):
        raise ApiError(401, "UNAUTHENTICATED", "Falta una llave de API válida.")


async def json_object(request: web.Request) -> dict[str, Any]:
    if request.content_type != "application/json":
        raise ApiError(400, "VALIDATION_ERROR", "El cuerpo debe enviarse como application/json.")
    try:
        body = json.loads(await request.read())
    except (ValueError, RecursionError):
        raise ApiError(400, "VALIDATION_ERROR", "El cuerpo no es un JSON válido.") from None
    if not isinstance(body, dict):
        raise ApiError(400, "VALIDATION_ERROR", "El cuerpo debe ser un objeto JSON.")
    return body


def invalid_field(field: str, message: str) -> ApiError:
    return ApiError(400, "VALIDATION_ERROR", "La solicitud tiene datos no válidos.", [(field, message)])


def user_id_field(body: dict[str, Any]) -> str:
    value = body.get("userId")
    if not isinstance(value, str) or not USER_ID_SHAPE.fullmatch(value):
        raise invalid_field("userId", "Debe tener de 1 a 128 caracteres visibles, sin comas ni espacios.")
    return value


def text_field(body: dict[str, Any], field: str, maximum: int) -> str:
    value = body.get(field)
    if not isinstance(value, str) or not value.strip() or len(value) > maximum or not _is_unicode(value):
        raise invalid_field(field, f"Debe ser un texto de 1 a {maximum} caracteres.")
    return value


def _is_unicode(value: str) -> bool:
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True
