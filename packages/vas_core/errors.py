"""Centralized typed errors and consistent API error envelope."""

from __future__ import annotations

from typing import Any

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from vas_core.logging import correlation_id_var, redact_obj


class VasError(Exception):
    def __init__(
        self,
        code: str,
        message: str,
        status_code: int = 400,
        details: dict[str, Any] | None = None,
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.details = details or {}


class AuthError(VasError):
    def __init__(self, message: str = "Authentication required", code: str = "auth_error") -> None:
        super().__init__(code=code, message=message, status_code=401)


class ForbiddenError(VasError):
    def __init__(self, message: str = "Access denied", details: dict[str, Any] | None = None) -> None:
        super().__init__(code="forbidden", message=message, status_code=403, details=details)


class NotFoundError(VasError):
    def __init__(self, message: str = "Resource not found") -> None:
        super().__init__(code="not_found", message=message, status_code=404)


class ConflictError(VasError):
    def __init__(self, message: str = "Resource conflict", details: dict[str, Any] | None = None) -> None:
        super().__init__(code="conflict", message=message, status_code=409, details=details)


class PolicyBlockedError(VasError):
    def __init__(self, message: str, details: dict[str, Any] | None = None) -> None:
        super().__init__(code="policy_blocked", message=message, status_code=403, details=details)


class ApprovalRequiredError(VasError):
    def __init__(self, message: str, approval_id: str, details: dict[str, Any] | None = None) -> None:
        merged = dict(details or {})
        merged["approval_id"] = approval_id
        super().__init__(code="approval_required", message=message, status_code=202, details=merged)


class RateLimitError(VasError):
    def __init__(self, message: str = "Rate limit exceeded", retry_after: float | None = None) -> None:
        details = {"retry_after_seconds": retry_after} if retry_after is not None else {}
        super().__init__(code="rate_limited", message=message, status_code=429, details=details)


def error_envelope(
    code: str,
    message: str,
    details: dict[str, Any] | None = None,
) -> dict[str, Any]:
    return {
        "error": {
            "code": code,
            "message": message,
            "details": redact_obj(details or {}),
            "correlation_id": correlation_id_var.get(),
        }
    }


def register_exception_handlers(app: FastAPI) -> None:
    from vas_core.models.types import ModelProviderError

    @app.exception_handler(ModelProviderError)
    async def handle_model_unavailable(_request: Request, exc: ModelProviderError) -> JSONResponse:
        return JSONResponse(
            status_code=503,
            content=error_envelope(
                "model_unavailable",
                "The configured model is unavailable. Please retry or configure an available provider.",
                {"provider": exc.provider, "category": exc.category, "retryable": exc.retryable},
            ),
        )

    @app.exception_handler(VasError)
    async def handle_vas_error(_request: Request, exc: VasError) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content=error_envelope(exc.code, exc.message, exc.details),
        )

    @app.exception_handler(HTTPException)
    async def handle_http_exception(_request: Request, exc: HTTPException) -> JSONResponse:
        return JSONResponse(
            status_code=exc.status_code,
            content=error_envelope("http_error", str(exc.detail)),
        )

    @app.exception_handler(RequestValidationError)
    async def handle_validation_error(_request: Request, exc: RequestValidationError) -> JSONResponse:
        return JSONResponse(
            status_code=422,
            content=error_envelope("validation_error", "Request validation failed", {"errors": exc.errors()}),
        )

    @app.exception_handler(Exception)
    async def handle_unexpected_error(_request: Request, _exc: Exception) -> JSONResponse:
        return JSONResponse(
            status_code=500,
            content=error_envelope("internal_error", "An unexpected server error occurred"),
        )
