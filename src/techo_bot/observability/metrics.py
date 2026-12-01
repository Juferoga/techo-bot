from prometheus_client import CollectorRegistry, Counter, Gauge, Histogram, generate_latest


class Metrics:
    def __init__(self, mode: str) -> None:
        self.registry = CollectorRegistry()
        self.http_requests = Counter(
            "bot_http_requests",
            "Peticiones HTTP atendidas",
            ["method", "route", "status"],
            registry=self.registry,
        )
        self.http_duration = Histogram(
            "bot_http_request_duration_seconds",
            "Duración de las peticiones HTTP",
            ["method", "route"],
            registry=self.registry,
        )
        self.updates = Counter(
            "bot_updates", "Mensajes recibidos desde el chat", ["kind"], registry=self.registry
        )
        self.link_attempts = Counter(
            "bot_link_attempts", "Intentos de vinculación", ["result"], registry=self.registry
        )
        self.portal_requests = Counter(
            "bot_portal_requests",
            "Llamadas a portal-api y cargas de archivos",
            ["operation", "outcome"],
            registry=self.registry,
        )
        self.notifications = Counter(
            "bot_notifications", "Avisos pedidos por POST /messages", ["result"], registry=self.registry
        )
        Gauge("bot_mode_info", "Modo del transporte", ["mode"], registry=self.registry).labels(mode).set(1)

    def render(self) -> bytes:
        return generate_latest(self.registry)
