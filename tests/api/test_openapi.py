from pathlib import Path

import yaml

from tests.support import running_bot

DOCUMENT = Path(__file__).resolve().parents[2] / "openapi" / "openapi.yaml"


async def test_openapi_describes_exactly_the_routes_of_the_service():
    document = yaml.safe_load(DOCUMENT.read_text(encoding="utf-8"))
    documented = {(method.upper(), path) for path, item in document["paths"].items() for method in item}
    async with running_bot() as bot:
        served = {
            (route.method, route.resource.canonical) for route in bot.client.server.app.router.routes()
        }

    assert document["openapi"] == "3.0.3"
    assert documented == served
