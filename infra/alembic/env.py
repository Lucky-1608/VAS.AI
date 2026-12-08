"""Alembic async migration environment."""

from __future__ import annotations

import asyncio
from logging.config import fileConfig

import vas_core.db.models  # noqa: F401 — ensure all tables are registered
from alembic import context
from sqlalchemy import pool, text
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config
from vas_core.config import get_settings
from vas_core.db.base import Base, _prepare_async_db_url

config = context.config
if config.config_file_name is not None:
    fileConfig(config.config_file_name)

target_metadata = Base.metadata


def get_url() -> str:
    url, _ = _prepare_async_db_url(get_settings().database_url)
    return url


def run_migrations_offline() -> None:
    context.configure(
        url=get_url(),
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )
    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    context.configure(connection=connection, target_metadata=target_metadata)
    with context.begin_transaction():
        if connection.dialect.name == "postgresql":
            # Rolling revisions can start together. Serialize schema upgrades.
            connection.execute(text("SELECT pg_advisory_xact_lock(842391042)"))
        context.run_migrations()


async def run_async_migrations() -> None:
    url, connect_args = _prepare_async_db_url(get_settings().database_url)
    section = config.get_section(config.config_ini_section) or {}
    section["sqlalchemy.url"] = url
    connectable = async_engine_from_config(
        section,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
        connect_args=connect_args,
    )
    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)
    await connectable.dispose()


def run_migrations_online() -> None:
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
