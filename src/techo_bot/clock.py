from collections.abc import Callable
from datetime import datetime
from zoneinfo import ZoneInfo

BOGOTA = ZoneInfo("America/Bogota")

Clock = Callable[[], datetime]


def bogota_now() -> datetime:
    return datetime.now(BOGOTA)
