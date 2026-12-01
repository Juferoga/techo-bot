from tests.doubles.portal import API_KEY


def environment(**changes: str) -> dict[str, str]:
    values = {
        "PORT": "8301",
        "APP_ENV": "local",
        "DB_HOST": "postgres",
        "DB_PORT": "5432",
        "DB_NAME": "techo",
        "DB_SCHEMA": "bot",
        "DB_USER": "bot_app",
        "DB_PASSWORD": "toy-db-password",
        "PORTAL_API_URL": "http://portal-api:8101",
        "API_KEY_BOT": API_KEY,
        "TELEGRAM_TOKEN": "",
    }
    return {**values, **changes}
