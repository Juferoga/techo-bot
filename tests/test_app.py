import subprocess
import sys
import textwrap
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

FAKE_MODE_SCRIPT = textwrap.dedent(
    """
    import asyncio
    import socket
    import sys

    import aiohttp

    from techo_bot.app import run
    from techo_bot.config import load_settings
    from tests.support_environment import environment

    hosts = set()
    resolve = socket.getaddrinfo
    connect = socket.socket.connect

    def recording_resolve(host, *args, **kwargs):
        hosts.add(str(host))
        return resolve(host, *args, **kwargs)

    def recording_connect(self, address):
        hosts.add(str(address[0]))
        return connect(self, address)

    socket.getaddrinfo = recording_resolve
    socket.socket.connect = recording_connect

    async def main():
        with socket.socket() as probe:
            probe.bind(("127.0.0.1", 0))
            port = probe.getsockname()[1]
        stop = asyncio.Event()
        task = asyncio.create_task(run(load_settings(environment(PORT=str(port))), stop))
        base = f"http://127.0.0.1:{port}"
        async with aiohttp.ClientSession() as session:
            for _ in range(200):
                try:
                    async with session.get(base + "/health") as response:
                        assert await response.json() == {"status": "UP"}
                    break
                except aiohttp.ClientConnectionError:
                    await asyncio.sleep(0.01)
            async with session.post(base + "/fake/updates", json={"chatId": 1, "text": "/start"}) as response:
                assert "Techo" in (await response.json())["replies"][0]
        stop.set()
        await task

    asyncio.run(main())
    assert not [name for name in sys.modules if name == "telegram" or name.startswith("telegram.")]
    assert hosts <= {"127.0.0.1", "0.0.0.0"}, hosts
    """
)


def test_fake_mode_serves_without_loading_or_contacting_telegram():
    result = subprocess.run(
        [sys.executable, "-c", FAKE_MODE_SCRIPT],
        cwd=ROOT,
        env={"PYTHONPATH": f"{ROOT / 'src'}:{ROOT}", "PYTHONDONTWRITEBYTECODE": "1"},
        capture_output=True,
        text=True,
        timeout=20,
    )

    assert result.returncode == 0, result.stderr
