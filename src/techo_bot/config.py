import re
from collections.abc import Mapping
from dataclasses import dataclass, field

ENVIRONMENTS = ("local", "dev", "staging", "prod")
FAKE_MODE_ENVIRONMENTS = ("local", "dev")
REQUIRED = (
    "PORT",
    "APP_ENV",
    "DB_HOST",
    "DB_PORT",
    "DB_NAME",
    "DB_SCHEMA",
    "DB_USER",
    "DB_PASSWORD",
    "PORTAL_API_URL",
    "API_KEY_BOT",
)
SCHEMA_NAME = re.compile(r"[a-z_][a-z0-9_]{0,62}")


class ConfigError(Exception):
    pass


@dataclass(frozen=True)
class DatabaseSettings:
    host: str
    port: int
    name: str
    schema: str
    user: str
    password: str = field(repr=False)


@dataclass(frozen=True)
class Settings:
    port: int
    app_env: str
    database: DatabaseSettings
    portal_api_url: str
    api_key: str = field(repr=False)
    telegram_token: str = field(default="", repr=False)

    @property
    def fake_mode(self) -> bool:
        return not self.telegram_token


def _port(env: Mapping[str, str], name: str) -> int:
    value = env[name].strip()
    if not value.isdecimal() or not 0 < int(value) <= 65535:
        raise ConfigError(f"{name} debe ser un puerto entre 1 y 65535")
    return int(value)


def load_settings(env: Mapping[str, str]) -> Settings:
    missing = [name for name in REQUIRED if not env.get(name, "").strip()]
    if missing:
        raise ConfigError("Faltan variables de entorno: " + ", ".join(missing))
    app_env = env["APP_ENV"].strip()
    if app_env not in ENVIRONMENTS:
        raise ConfigError("APP_ENV debe ser uno de: " + ", ".join(ENVIRONMENTS))
    schema = env["DB_SCHEMA"].strip()
    if not SCHEMA_NAME.fullmatch(schema):
        raise ConfigError("DB_SCHEMA no es un nombre de esquema válido")
    portal_api_url = env["PORTAL_API_URL"].strip().rstrip("/")
    if not portal_api_url.startswith(("http://", "https://")):
        raise ConfigError("PORTAL_API_URL debe empezar por http:// o https://")
    telegram_token = env.get("TELEGRAM_TOKEN", "").strip()
    if not telegram_token and app_env not in FAKE_MODE_ENVIRONMENTS:
        raise ConfigError(
            f"Falta TELEGRAM_TOKEN: con APP_ENV={app_env} el bot no arranca. "
            "El modo falso solo se permite con APP_ENV local o dev."
        )
    return Settings(
        port=_port(env, "PORT"),
        app_env=app_env,
        database=DatabaseSettings(
            host=env["DB_HOST"].strip(),
            port=_port(env, "DB_PORT"),
            name=env["DB_NAME"].strip(),
            schema=schema,
            user=env["DB_USER"].strip(),
            password=env["DB_PASSWORD"],
        ),
        portal_api_url=portal_api_url,
        api_key=env["API_KEY_BOT"].strip(),
        telegram_token=telegram_token,
    )
