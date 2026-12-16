"""Ambiente Alembic. La connessione arriva da luma.storage.db.run_migrations
oppure, da riga di comando, da LUMA_DATABASE_URL / LUMA_DATA_DIR."""

from __future__ import annotations

import asyncio

from alembic import context
from sqlalchemy.engine import Connection

from luma.storage.models import Base

config = context.config
target_metadata = Base.metadata


def _configure(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        render_as_batch=True,
        compare_type=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_offline() -> None:
    from luma.config import Settings

    context.configure(
        url=Settings().effective_database_url,
        target_metadata=target_metadata,
        literal_binds=True,
        render_as_batch=True,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_online() -> None:
    connection = config.attributes.get("connection")
    if connection is not None:
        _configure(connection)
        return

    from luma.config import Settings
    from luma.storage.db import create_engine

    async def _go() -> None:
        engine = create_engine(Settings().effective_database_url)
        async with engine.begin() as conn:
            await conn.run_sync(_configure)
        await engine.dispose()

    asyncio.run(_go())


if context.is_offline_mode():
    run_offline()
else:
    run_online()
