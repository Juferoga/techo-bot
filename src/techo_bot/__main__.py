import asyncio
import logging
import os
import signal
import sys

from techo_bot.app import run
from techo_bot.config import ConfigError, Settings, load_settings
from techo_bot.observability.log_setup import Redactor, configure_logging

logger = logging.getLogger("techo_bot")


async def _serve(settings: Settings) -> None:
    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for number in (signal.SIGINT, signal.SIGTERM):
        loop.add_signal_handler(number, stop.set)
    await run(settings, stop)


def main() -> int:
    try:
        settings = load_settings(os.environ)
    except ConfigError as error:
        print(error, file=sys.stderr)
        return 2
    configure_logging(
        Redactor(settings.telegram_token, (settings.api_key, settings.database.password))
    )
    try:
        asyncio.run(_serve(settings))
    except Exception:
        logger.critical("El bot se detuvo por un error", exc_info=True)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
