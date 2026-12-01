import os
from contextlib import asynccontextmanager
from datetime import timedelta

import pytest

from techo_bot.config import DatabaseSettings
from techo_bot.linking.postgres import PostgresLinkRepository, create_pool
from techo_bot.linking.repository import StorageError
from tests.doubles.clock import ManualClock
from tests.doubles.links import InMemoryLinkRepository

POSTGRES = pytest.param(
    "postgres",
    marks=pytest.mark.skipif(
        not os.environ.get("TEST_DB_HOST"), reason="define TEST_DB_HOST para probar contra Postgres"
    ),
)


@asynccontextmanager
async def repository_of(kind):
    if kind == "memory":
        yield InMemoryLinkRepository()
        return
    pool = await create_pool(
        DatabaseSettings(
            host=os.environ["TEST_DB_HOST"],
            port=int(os.environ.get("TEST_DB_PORT", "5432")),
            name="techo",
            schema="bot",
            user="bot_app",
            password=os.environ["TEST_DB_PASSWORD"],
        )
    )
    try:
        async with pool.acquire() as connection:
            await connection.execute("DELETE FROM link_codes")
            await connection.execute("DELETE FROM chat_links")
        yield PostgresLinkRepository(pool)
    finally:
        await pool.close()


@pytest.mark.parametrize("kind", ["memory", POSTGRES])
async def test_codes_are_single_use_expire_and_are_replaced(kind):
    now = ManualClock().now
    later = now + timedelta(minutes=10)
    async with repository_of(kind) as repository:
        assert await repository.save_code("AAAAAA", "inquilino.demo", later, now)
        assert not await repository.save_code("AAAAAA", "propietario.demo", later, now)
        assert await repository.save_code("BBBBBB", "inquilino.demo", later, now)

        assert await repository.redeem_code("AAAAAA", 1, now) is None
        assert await repository.redeem_code("BBBBBB", 1, later) is None
        assert await repository.redeem_code("BBBBBB", 1, now) == "inquilino.demo"
        assert await repository.redeem_code("BBBBBB", 2, now) is None
        assert not await repository.save_code("BBBBBB", "tecnico.demo", later, now)
        assert await repository.save_code("BBBBBB", "tecnico.demo", later + later.resolution, later)


@pytest.mark.parametrize("kind", ["memory", POSTGRES])
async def test_each_user_and_each_chat_keep_a_single_link(kind):
    now = ManualClock().now
    later = now + timedelta(minutes=10)
    async with repository_of(kind) as repository:
        for code, user, chat in [
            ("AAAAAA", "inquilino.demo", 1),
            ("BBBBBB", "inquilino.demo", -5_000_000_000),
            ("CCCCCC", "propietario.demo", -5_000_000_000),
        ]:
            await repository.save_code(code, user, later, now)
            await repository.redeem_code(code, chat, now)

        assert await repository.user_for_chat(1) is None
        assert await repository.chat_for_user("inquilino.demo") is None
        assert await repository.user_for_chat(-5_000_000_000) == "propietario.demo"
        assert await repository.chat_for_user("propietario.demo") == -5_000_000_000


async def test_an_unreachable_database_is_reported_as_a_storage_error():
    pool = await create_pool(
        DatabaseSettings("127.0.0.1", 1, "techo", "bot", "bot_app", "toy-db-password")
    )
    try:
        with pytest.raises(StorageError):
            await PostgresLinkRepository(pool).user_for_chat(1)
    finally:
        await pool.close()
