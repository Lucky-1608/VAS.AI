"""Typed configuration and UTC time utilities for VAS OS."""

from __future__ import annotations

from datetime import datetime, timezone
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic import AliasChoices, Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


def utc_now() -> datetime:
    """Return timezone-aware UTC datetime."""
    return datetime.now(timezone.utc)


def utc_iso() -> str:
    """Return ISO-8601 UTC string with Z suffix."""
    return utc_now().isoformat().replace("+00:00", "Z")


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="VAS_",
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    env: Literal["development", "test", "staging", "production"] = "development"
    debug: bool = False
    public_demo_mode: bool = True
    allow_seed_users: bool = True

    database_url: str = ""
    storage_root: Path = Path("./data/uploads")

    @field_validator("database_url", mode="before")
    @classmethod
    def _normalize_database_url(cls, v: object) -> str:
        url = str(v or "").strip()
        if url.startswith("postgres://"):
            return "postgresql+asyncpg://" + url[len("postgres://") :]
        if url.startswith("postgresql://"):
            return "postgresql+asyncpg://" + url[len("postgresql://") :]
        return url

    jwt_secret: str = Field(
        default="dev-only-insecure-secret-change-before-production-32bytes",
        min_length=32,
    )
    jwt_algorithm: str = "HS256"
    jwt_access_ttl_minutes: int = 30
    jwt_refresh_ttl_days: int = 7
    cookie_samesite: Literal["lax", "strict", "none"] = "lax"
    cookie_secure: bool | None = None
    credential_encryption_key: str = ""
    webhook_signing_secret: str = "dev-webhook-hmac-secret-change-me"

    cors_origins: str = "http://localhost:5173,http://127.0.0.1:5173"
    max_request_bytes: int = 10 * 1024 * 1024
    rate_limit_rpm: int = 120
    trusted_hosts: str = "localhost,127.0.0.1"

    default_model_provider: str = "fake"
    primary_provider: str = Field(
        default="oracle_ollama",
        validation_alias=AliasChoices("VAS_PRIMARY_PROVIDER", "VAS_DEFAULT_MODEL_PROVIDER"),
    )
    fallback_enabled: bool = Field(
        default=True,
        validation_alias=AliasChoices("VAS_FALLBACK_ENABLED", "fallback_enabled"),
    )
    privacy_mode: Literal["local_only", "remote_permitted"] = "local_only"
    provider_rpm_cap: int = 40

    # Oracle Cloud self-hosted Ollama (OpenAI-compatible inference endpoint ONLY; credentials server-side)
    oracle_ollama_base_url: str = Field(
        default="https://jarvis-ollama-in.duckdns.org/v1",
        validation_alias=AliasChoices("ORACLE_OLLAMA_BASE_URL", "VAS_ORACLE_OLLAMA_BASE_URL"),
    )
    oracle_ollama_api_key: str = Field(
        default="",
        validation_alias=AliasChoices("ORACLE_OLLAMA_API_KEY", "VAS_ORACLE_OLLAMA_API_KEY"),
    )
    oracle_ollama_model: str = Field(
        default="",
        validation_alias=AliasChoices("ORACLE_OLLAMA_MODEL", "VAS_ORACLE_OLLAMA_MODEL"),
    )
    oracle_max_concurrency: int = 1
    oracle_connect_timeout_seconds: float = 10.0
    oracle_generation_timeout_seconds: float = 90.0

    ollama_base_url: str = "http://localhost:11434"
    ollama_default_model: str = "llama3.1:8b"
    remote_openai_base_url: str = ""
    remote_openai_api_key: str = ""
    remote_openai_model: str = ""
    gemini_api_key: str = ""
    groq_api_key: str = ""
    openrouter_api_key: str = ""
    nvidia_api_key: str = ""

    enable_live_web_search: bool = False
    github_token: str = ""

    worker_poll_interval_seconds: float = 1.0
    worker_lease_seconds: int = 60
    worker_max_concurrency: int = 4

    @property
    def secure_cookies(self) -> bool:
        return self.cookie_secure if self.cookie_secure is not None else self.env == "production"

    @model_validator(mode="after")
    def validate_cookie_policy(self) -> "Settings":
        if self.cookie_samesite == "none" and not self.secure_cookies:
            raise ValueError("SameSite=None requires secure cookies over HTTPS")
        if self.env == "production" and "allow_seed_users" not in self.model_fields_set:
            self.allow_seed_users = False
        return self

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    def ensure_storage_root(self) -> Path:
        self.storage_root.mkdir(parents=True, exist_ok=True)
        return self.storage_root


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    return Settings()
