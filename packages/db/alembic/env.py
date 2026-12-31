"""Alembic environment for the Dev Studio OS database.

Runs async because ``studio_db.Database`` owns an async engine. Offline mode
generates SQL without connecting (used for Postgres dialect previews). Online
mode applies migrations to the configured database.
"""

from __future__ import annotations

import asyncio
from logging.config import fileConfig

from alembic import context
from sqlalchemy import Connection, pool
from sqlalchemy.ext.asyncio import AsyncEngine, create_async_engine
from studio_db.base import Base  # noqa: E402  (imported late to keep Alembic's path setup first)
from studio_db.models import *  # noqa: F401,F403,E402  (registers every model with Base.metadata)

# this is the Alembic Config object, which provides
# access to the values within the .ini file in use.
config = context.config

# Interpret the config file for Python logging.
# This line sets up loggers basically.
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

# add your model's MetaData object here
# for 'autogenerate' support
target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode.

    Generates SQL without connecting to a database. Used to preview the Postgres
    dialect DDL without a live Postgres server.
    """
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata)

    with context.begin_transaction():
        context.run_migrations()


async def run_migrations_online() -> None:
    """Run migrations in 'online' mode against the configured database."""
    url = config.get_main_option("sqlalchemy.url")
    if not url:
        raise RuntimeError(
            "no 'sqlalchemy.url' in the Alembic config; pass -x url=... or set it in alembic.ini"
        )
    connectable: AsyncEngine = create_async_engine(url, poolclass=pool.NullPool)

    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)

    await connectable.dispose()


if context.is_offline_mode():
    run_migrations_offline()
else:
    asyncio.run(run_migrations_online())
