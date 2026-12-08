"""Shared pytest fixtures for VAS OS backend, security, and domain integration tests."""

from __future__ import annotations

import os
from collections.abc import AsyncGenerator
from pathlib import Path

import pytest
import pytest_asyncio
import vas_core.config as cfg_mod
import vas_core.db.base as db_base
import vas_core.models.gateway as gw_mod
from httpx import ASGITransport, AsyncClient
from vas_core.db.base import create_all_tables, get_session_factory, init_engine
from vas_core.db.seed import seed_demo_data

import apps.api.deps as deps_mod
from apps.api.main import create_app


@pytest_asyncio.fixture
async def test_env(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> AsyncGenerator[dict[str, object], None]:
    """Spin up an isolated database + FastAPI app per test module/function."""
    pg_url = os.environ.get("VAS_TEST_DATABASE_URL")
    db_url = pg_url or f"sqlite+aiosqlite:///{(tmp_path / 'test_vas.db').as_posix()}"

    monkeypatch.setenv("VAS_DATABASE_URL", db_url)
    monkeypatch.setenv("VAS_STORAGE_ROOT", str(tmp_path / "uploads"))
    monkeypatch.setenv("VAS_ALLOW_SEED_USERS", "true")
    monkeypatch.setenv("VAS_PUBLIC_DEMO_MODE", "true")
    monkeypatch.setenv("VAS_DEFAULT_MODEL_PROVIDER", "fake")
    monkeypatch.setenv("VAS_PRIMARY_PROVIDER", "fake")
    monkeypatch.setenv("ORACLE_OLLAMA_API_KEY", "")
    monkeypatch.setenv("ORACLE_OLLAMA_MODEL", "")
    monkeypatch.setenv("VAS_PRIVACY_MODE", "local_only")
    monkeypatch.setenv("VAS_JWT_SECRET", "test-only-32-byte-secret-value-for-pytest-suite")
    monkeypatch.setenv("VAS_WEBHOOK_SIGNING_SECRET", "test-webhook-secret-hmac")

    cfg_mod.get_settings.cache_clear()
    deps_mod._container = None
    gw_mod._default_gateway = None
    db_base._engine = None
    db_base._session_factory = None

    engine = init_engine(db_url)
    await create_all_tables(engine)
    factory = get_session_factory()
    async with factory() as db:
        await seed_demo_data(db)

    app = create_app()
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://testserver") as client:
        yield {"client": client, "app": app, "factory": factory, "tmp_path": tmp_path}

    await engine.dispose()
    cfg_mod.get_settings.cache_clear()
    deps_mod._container = None
    gw_mod._default_gateway = None


async def login_headers(
    client: AsyncClient,
    email: str = "admin@demo.local",
    password: str = "AdminPass123!",
    tenant_slug: str = "demo-alpha",
) -> tuple[dict[str, str], dict[str, object]]:
    res = await client.post(
        "/api/v1/auth/login",
        json={"email": email, "password": password, "tenant_slug": tenant_slug},
    )
    assert res.status_code == 200, res.text
    data = res.json()
    return {"Authorization": f"Bearer {data['access_token']}"}, data
