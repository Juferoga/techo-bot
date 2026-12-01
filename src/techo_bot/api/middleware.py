import logging
import time
from collections.abc import Awaitable, Callable

from aiohttp import web

from techo_bot.api.problems import ApiError, problem
from techo_bot.conversation.messages import TransportError
from techo_bot.linking.repository import StorageError
from techo_bot.observability.context import bound_context, new_context
from techo_bot.observability.log_setup import log_fields, stack_without_messages
from techo_bot.observability.metrics import Metrics

KNOWN_METHODS = ("GET", "HEAD", "POST", "PUT", "PATCH", "DELETE", "OPTIONS")
UNLOGGED_PATHS = ("/health", "/metrics")
HTTP_ERRORS = {
    404: ("NOT_FOUND", "El recurso no existe."),
    405: ("METHOD_NOT_ALLOWED", "El método no está permitido en este recurso."),
    413: ("PAYLOAD_TOO_LARGE", "El cuerpo de la petición es demasiado grande."),
}

logger = logging.getLogger(__name__)

Handler = Callable[[web.Request], Awaitable[web.StreamResponse]]


def _route(request: web.Request) -> str:
    resource = request.match_info.route.resource
    return resource.canonical if resource is not None else "unmatched"


async def _respond(request: web.Request, handler: Handler, request_id: str) -> web.StreamResponse:
    try:
        return await handler(request)
    except ApiError as error:
        return problem(error, request.path, request_id)
    except web.HTTPException as error:
        code, detail = HTTP_ERRORS.get(error.status, ("VALIDATION_ERROR", "La petición no es válida."))
        response = problem(ApiError(error.status, code, detail), request.path, request_id)
        if "Allow" in error.headers:
            response.headers["Allow"] = error.headers["Allow"]
        return response
    except StorageError as error:
        logger.error("La base de datos no respondió: %s", error)
        failure = ApiError(503, "UPSTREAM_ERROR", "La base de datos no está disponible.")
    except TransportError as error:
        logger.warning("El canal de mensajes falló: %s", type(error).__name__)
        failure = ApiError(502, "UPSTREAM_ERROR", "No se pudo entregar el mensaje.")
    except Exception as error:
        logger.error(
            "Error inesperado al atender una petición: %s",
            type(error).__name__,
            extra=log_fields(stack=stack_without_messages(error)),
        )
        failure = ApiError(500, "INTERNAL_ERROR", "Ocurrió un error inesperado.")
    return problem(failure, request.path, request_id)


def observability_middleware(metrics: Metrics):
    @web.middleware
    async def middleware(request: web.Request, handler: Handler) -> web.StreamResponse:
        context = new_context(
            request.headers.get("X-Request-Id"),
            request.headers.get("traceparent"),
            request.headers.getall("tracestate", []),
        )
        started = time.perf_counter()
        with bound_context(context):
            response = await _respond(request, handler, context.request_id)
            response.headers["X-Request-Id"] = context.request_id
            method = request.method if request.method in KNOWN_METHODS else "OTHER"
            route = _route(request)
            elapsed = time.perf_counter() - started
            metrics.http_requests.labels(method, route, str(response.status)).inc()
            metrics.http_duration.labels(method, route).observe(elapsed)
            if request.path not in UNLOGGED_PATHS:
                logger.info(
                    "Petición atendida",
                    extra=log_fields(
                        method=method,
                        route=route,
                        status=response.status,
                        durationMs=round(elapsed * 1000, 3),
                    ),
                )
        return response

    return middleware
