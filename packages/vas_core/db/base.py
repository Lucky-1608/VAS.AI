"""SQLAlchemy async database base, session factory, and UTC mixins."""

from __future__ import annotations

import uuid
from collections.abc import AsyncGenerator
from datetime import datetime
from urllib.parse import parse_qsl, urlencode, urlsplit, urlunsplit

from sqlalchemy import DateTime, String
from sqlalchemy.engine import URL, make_url
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from vas_core.config import get_settings, utc_now


def new_uuid() -> str:
    return str(uuid.uuid4())


class Base(DeclarativeBase):
    pass


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=utc_now, onupdate=utc_now, nullable=False
    )


class TenantScopedMixin(TimestampMixin):
    id: Mapped[str] = mapped_column(String(36), primary_key=True, default=new_uuid)
    tenant_id: Mapped[str] = mapped_column(String(36), index=True, nullable=False)


_engine: AsyncEngine | None = None
_session_factory: async_sessionmaker[AsyncSession] | None = None


def normalize_database_url(database_url: str | URL) -> URL:
    """Select asyncpg for provider-issued Postgres URLs without rebuilding credentials.

    Render and other providers return ``postgresql://`` (or ``postgres://``).
    Changing only SQLAlchemy's parsed driver preserves escaped passwords, IPv6
    hosts, ports, database names, and repeated query parameters. Explicit drivers
    and SQLite URLs remain untouched.
    """
    url = make_url(database_url)
    if url.drivername in {"postgres", "postgresql"}:
        url = url.set(drivername="postgresql+asyncpg")
    return url


def _prepare_async_db_url(raw_url: str) -> tuple[str, dict[str, object]]:
    """Normalize PostgreSQL URLs for asyncpg and configure Supabase/PgBouncer connect_args."""
    url = raw_url.strip()
    if not url:
        raise RuntimeError(
            "VAS_DATABASE_URL is not configured. Set it in .env to your Supabase PostgreSQL connection string."
        )
    url = normalize_database_url(url).render_as_string(hide_password=False)

    connect_args: dict[str, object] = {}
    if url.startswith("sqlite"):
        connect_args = {"check_same_thread": False}
        return url, connect_args

    parsed = urlsplit(url)
    query_pairs = parse_qsl(parsed.query, keep_blank_values=True)
    filtered_pairs: list[tuple[str, str]] = []
    ssl_mode: str | None = None
    for k, v in query_pairs:
        if k.lower() == "sslmode":
            ssl_mode = v.lower()
        else:
            filtered_pairs.append((k, v))

    host = (parsed.hostname or "").lower()
    is_supabase = "supabase.co" in host or "supabase.com" in host
    if ssl_mode in {"require", "verify-ca", "verify-full"} or is_supabase:
        connect_args["ssl"] = "require"
    if "pooler.supabase.com" in host or parsed.port == 6543:
        connect_args["statement_cache_size"] = 0

    clean_url = urlunsplit(parsed._replace(query=urlencode(filtered_pairs)))
    return clean_url, connect_args


def init_engine(database_url: str | None = None) -> AsyncEngine:
    global _engine, _session_factory
    raw_url = database_url or get_settings().database_url
    url, connect_args = _prepare_async_db_url(raw_url)
    _engine = create_async_engine(
        url,
        echo=False,
        future=True,
        pool_pre_ping=True,
        connect_args=connect_args,
    )
    _session_factory = async_sessionmaker(_engine, expire_on_commit=False, class_=AsyncSession)
    return _engine


def get_engine() -> AsyncEngine:
    if _engine is None:
        return init_engine()
    return _engine


def get_session_factory() -> async_sessionmaker[AsyncSession]:
    if _session_factory is None:
        init_engine()
    assert _session_factory is not None
    return _session_factory


async def get_db() -> AsyncGenerator[AsyncSession, None]:
    factory = get_session_factory()
    async with factory() as session:
        yield session


async def create_all_tables(engine: AsyncEngine | None = None) -> None:
    from sqlalchemy import text

    target = engine or get_engine()
    async with target.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        # Non-destructive backfill for existing SQLite or PostgreSQL DBs upgraded across minor schema additions
        dialect = target.url.get_backend_name()
        if dialect == "sqlite":
            cols = {row[1] for row in (await conn.execute(text("PRAGMA table_info(users)"))).fetchall()}
            if "is_guest" not in cols:
                await conn.execute(text("ALTER TABLE users ADD COLUMN is_guest BOOLEAN NOT NULL DEFAULT 0"))
            if "expires_at" not in cols:
                await conn.execute(text("ALTER TABLE users ADD COLUMN expires_at DATETIME"))
            plan_cols = {
                row[1] for row in (await conn.execute(text("PRAGMA table_info(plan_versions)"))).fetchall()
            }
            if "provenance_json" not in plan_cols:
                await conn.execute(text("ALTER TABLE plan_versions ADD COLUMN provenance_json JSON NOT NULL DEFAULT '{}'"))
        elif dialect == "postgresql":
            await conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS is_guest BOOLEAN NOT NULL DEFAULT FALSE"))
            await conn.execute(text("ALTER TABLE users ADD COLUMN IF NOT EXISTS expires_at TIMESTAMPTZ"))
            await conn.execute(text("ALTER TABLE plan_versions ADD COLUMN IF NOT EXISTS provenance_json JSON NOT NULL DEFAULT '{}'"))
