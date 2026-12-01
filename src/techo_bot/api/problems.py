from collections.abc import Sequence

from aiohttp import web

TITLES = {
    400: "Solicitud incorrecta",
    401: "No autorizado",
    404: "No encontrado",
    405: "Método no permitido",
    413: "Contenido demasiado grande",
    500: "Error interno del servidor",
    502: "Puerta de enlace incorrecta",
    503: "Servicio no disponible",
}


class ApiError(Exception):
    def __init__(
        self,
        status: int,
        code: str,
        detail: str,
        errors: Sequence[tuple[str, str]] = (),
    ) -> None:
        super().__init__(detail)
        self.status = status
        self.code = code
        self.detail = detail
        self.errors = errors


def problem(error: ApiError, instance: str, request_id: str) -> web.Response:
    body = {
        "type": "about:blank",
        "title": TITLES.get(error.status, "Error"),
        "status": error.status,
        "detail": error.detail,
        "instance": instance,
        "code": error.code,
        "requestId": request_id,
        "errors": [{"field": field, "message": message} for field, message in error.errors],
    }
    return web.json_response(body, status=error.status, content_type="application/problem+json")
