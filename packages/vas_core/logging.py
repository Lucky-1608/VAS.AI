"""Structured JSON logging with correlation IDs and secret redaction."""

from __future__ import annotations

import json
import logging
import re
from contextvars import ContextVar
from typing import Any

from vas_core.config import utc_iso

correlation_id_var: ContextVar[str] = ContextVar("correlation_id", default="-")

SECRET_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"(?i)(bearer\s+)[A-Za-z0-9\-._~+/]+=*"), r"\1[REDACTED]"),
    (re.compile(r"eyJ[A-Za-z0-9_\-]+\.eyJ[A-Za-z0-9_\-]+\.[A-Za-z0-9_\-]+"), "[REDACTED_JWT]"),
    (re.compile(r"(?i)(sk-[A-Za-z0-9]{16,})"), "[REDACTED_API_KEY]"),
    (re.compile(r"(?i)(ghp_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})"), "[REDACTED_GH_TOKEN]"),
    (re.compile(r"(?i)(AIza[0-9A-Za-z\-_]{25,})"), "[REDACTED_GOOGLE_KEY]"),
    (
        re.compile(r'(?i)("?(?:password|secret|token|api_key|authorization)"?\s*[:=]\s*"?)([^"\s,}]+)'),
        r"\1[REDACTED]",
    ),
]


def redact_text(value: str) -> str:
    """Mask suspected tokens, JWTs, API keys, and passwords."""
    result = value
    for pattern, replacement in SECRET_PATTERNS:
        result = pattern.sub(replacement, result)
    return result


def redact_obj(obj: Any) -> Any:
    """Recursively redact sensitive fields and patterns inside dicts/lists/strings."""
    sensitive_keys = {
        "password",
        "password_hash",
        "secret",
        "jwt_secret",
        "token",
        "access_token",
        "refresh_token",
        "api_key",
        "authorization",
        "cookie",
        "credential",
        "private_key",
    }
    if isinstance(obj, str):
        return redact_text(obj)
    if isinstance(obj, dict):
        sanitized: dict[str, Any] = {}
        for k, v in obj.items():
            if str(k).lower() in sensitive_keys:
                sanitized[k] = "[REDACTED]"
            else:
                sanitized[k] = redact_obj(v)
        return sanitized
    if isinstance(obj, list):
        return [redact_obj(item) for item in obj]
    return obj


class RedactingJsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": utc_iso(),
            "level": record.levelname,
            "logger": record.name,
            "correlation_id": correlation_id_var.get(),
            "message": redact_text(record.getMessage()),
        }
        extra_data = getattr(record, "extra_data", None)
        if isinstance(extra_data, dict):
            payload["data"] = redact_obj(extra_data)
        if record.exc_info:
            payload["exception"] = redact_text(self.formatException(record.exc_info))
        return json.dumps(payload, default=str)


def configure_logging(level: str = "INFO") -> None:
    root = logging.getLogger()
    root.setLevel(getattr(logging, level.upper(), logging.INFO))
    handler = logging.StreamHandler()
    handler.setFormatter(RedactingJsonFormatter())
    root.handlers = [handler]


def get_logger(name: str) -> logging.Logger:
    return logging.getLogger(name)
