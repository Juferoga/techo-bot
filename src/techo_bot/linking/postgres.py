from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import datetime

import asyncpg

from techo_bot.config import DatabaseSettings
from techo_bot.linking.repository import StorageError

TIMEOUT_SECONDS = 5
MAXIMUM_CONNECTIONS = 5


async def create_pool(settings: DatabaseSettings) -> asyncpg.Pool:
    return await asyncpg.create_pool(
        host=settings.host,
        port=settings.port,
        database=settings.name,
        user=settings.user,
        password=settings.password,
        min_size=0,
        max_size=MAXIMUM_CONNECTIONS,
        timeout=TIMEOUT_SECONDS,
        command_timeout=TIMEOUT_SECONDS,
        server_settings={"search_path": settings.schema},
    )


class PostgresLinkRepository:
    def __init__(self, pool: asyncpg.Pool) -> None:
        self._pool = pool

    @asynccontextmanager
    async def _transaction(self) -> AsyncIterator[asyncpg.Connection]:
        try:
            async with self._pool.acquire(timeout=TIMEOUT_SECONDS) as connection:
                async with connection.transaction():
                    yield connection
        except (asyncpg.PostgresError, asyncpg.InterfaceError, OSError, TimeoutError) as error:
            raise StorageError(type(error).__name__) from error

    async def save_code(self, code: str, user_id: str, expires_at: datetime, now: datetime) -> bool:
        async with self._transaction() as connection:
            await connection.execute(
                "DELETE FROM link_codes WHERE (user_id = $1 AND used_at IS NULL) OR expires_at <= $2",
                user_id,
                now,
            )
            saved = await connection.fetchval(
                "INSERT INTO link_codes (code, user_id, expires_at) VALUES ($1, $2, $3) "
                "ON CONFLICT (code) DO NOTHING RETURNING code",
                code,
                user_id,
                expires_at,
            )
        return saved is not None

    async def redeem_code(self, code: str, chat_id: int, now: datetime) -> str | None:
        async with self._transaction() as connection:
            user_id = await connection.fetchval(
                "UPDATE link_codes SET used_at = $2 "
                "WHERE code = $1 AND used_at IS NULL AND expires_at > $2 RETURNING user_id",
                code,
                now,
            )
            if user_id is not None:
                await connection.execute(
                    "DELETE FROM chat_links WHERE chat_id = $1 OR user_id = $2", chat_id, user_id
                )
                await connection.execute(
                    "INSERT INTO chat_links (user_id, chat_id, linked_at) VALUES ($1, $2, $3)",
                    user_id,
                    chat_id,
                    now,
                )
        return user_id

    async def user_for_chat(self, chat_id: int) -> str | None:
        async with self._transaction() as connection:
            return await connection.fetchval("SELECT user_id FROM chat_links WHERE chat_id = $1", chat_id)

    async def chat_for_user(self, user_id: str) -> int | None:
        async with self._transaction() as connection:
            return await connection.fetchval("SELECT chat_id FROM chat_links WHERE user_id = $1", user_id)
