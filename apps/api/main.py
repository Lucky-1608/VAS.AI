"""VAS OS FastAPI main entry point."""

from __future__ import annotations

import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from sqlalchemy import text
from vas_core.config import get_settings
from vas_core.db.base import create_all_tables, get_session_factory
from vas_core.db.seed import seed_demo_data
from vas_core.errors import error_envelope, register_exception_handlers
from vas_core.logging import configure_logging, correlation_id_var

from apps.api.routers import auth as auth_router
from apps.api.routers import core as core_router
from apps.api.routers import domains as domains_router


@asynccontextmanager
async def lifespan(_app: FastAPI) -> AsyncIterator[None]:
    settings = get_settings()
    configure_logging("DEBUG" if settings.debug else "INFO")
    settings.ensure_storage_root()
    if settings.env != "production":
        await create_all_tables()
    if settings.allow_seed_users:
        factory = get_session_factory()
        async with factory() as db:
            await seed_demo_data(db)
    yield


def create_app() -> FastAPI:
    settings = get_settings()
    app = FastAPI(
        title="VAS OS API",
        version="0.1.0",
        openapi_url="/api/v1/openapi.json",
        docs_url="/api/v1/docs",
        redoc_url="/api/v1/redoc",
        lifespan=lifespan,
    )

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origin_list,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Correlation-ID", "X-Vas-Timestamp", "X-Vas-Signature"],
    )

    @app.middleware("http")
    async def correlation_and_size_guard(request: Request, call_next):
        cid = request.headers.get("X-Correlation-ID") or str(uuid.uuid4())
        token = correlation_id_var.set(cid)
        try:
            origin = request.headers.get("origin")
            if request.method not in {"GET", "HEAD", "OPTIONS"} and origin and origin not in settings.cors_origin_list:
                return JSONResponse(status_code=403, content=error_envelope("origin_not_allowed", "Request origin is not allowed."))
            content_length = request.headers.get("content-length")
            try:
                length = int(content_length) if content_length else 0
            except ValueError:
                return JSONResponse(status_code=400, content=error_envelope("invalid_content_length", "Invalid Content-Length header."))
            if length < 0:
                return JSONResponse(status_code=400, content=error_envelope("invalid_content_length", "Invalid Content-Length header."))
            if length > settings.max_request_bytes:
                return JSONResponse(
                    status_code=413,
                    content=error_envelope("payload_too_large", "Request body exceeds configured size limit."),
                )
            response = await call_next(request)
            response.headers["X-Correlation-ID"] = cid
            response.headers["X-Content-Type-Options"] = "nosniff"
            response.headers["X-Frame-Options"] = "DENY"
            return response
        finally:
            correlation_id_var.reset(token)

    register_exception_handlers(app)

    @app.get("/health", tags=["health"])
    async def health() -> dict[str, str]:
        """Minimal public liveness endpoint (leaks zero internal config/version/DB info)."""
        return {"status": "ok"}

    @app.get("/ready", tags=["health"])
    async def ready() -> dict[str, str]:
        """Readiness check verifying database connectivity without exposing connection details."""
        factory = get_session_factory()
        async with factory() as db:
            await db.execute(text("SELECT 1"))
        return {"status": "ready"}

    app.include_router(auth_router.router)
    app.include_router(core_router.router)
    app.include_router(domains_router.router)
    return app


app = create_app()
