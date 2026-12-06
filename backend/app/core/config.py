"""Centralized application settings backed by pydantic-settings."""

from __future__ import annotations

import json
from collections.abc import Iterable
from functools import lru_cache
from pathlib import Path
from typing import Annotated, Any, Literal, Self

from pydantic import Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict
from sqlalchemy.engine.url import make_url

from app.db.config import DEFAULT_DATABASE_URL, DEFAULT_RETENTION_DAYS
from app.security.validators import (
    DEFAULT_ALLOWED_AUDIO_MIME_TYPES,
    DEFAULT_ALLOWED_LANGUAGES,
)

REPO_ROOT = Path(__file__).resolve().parents[3]
LOCAL_ONLY_PROVIDERS = frozenset({"local", "mock"})
PLACEHOLDER_SECRET_PREFIXES = (
    "change-me",
    "replace-me",
    "your-",
    "example",
    "dummy",
    "placeholder",
)


class ConfigurationError(RuntimeError):
    """Raised on startup when required secrets or safe settings are missing."""


def _has_secret(value: SecretStr | None) -> bool:
    return value is not None and bool(value.get_secret_value().strip())


def _parse_string_list(
    value: Any,
    *,
    field_name: str,
    lowercase: bool = False,
) -> list[str]:
    """Parse a list of strings from a JSON array string, CSV string, or iterable."""
    if isinstance(value, str):
        raw = value.strip()
        if not raw:
            return []
        if raw.startswith("["):
            loaded = json.loads(raw)
            if not isinstance(loaded, list):
                raise ValueError(f"{field_name} JSON must be an array of strings.")
            items = [str(item).strip() for item in loaded if str(item).strip()]
        else:
            items = [item.strip() for item in raw.split(",") if item.strip()]
    elif isinstance(value, (list, tuple, set)):
        items = [str(item).strip() for item in value if str(item).strip()]
    else:
        raise ValueError(f"{field_name} must be a comma-separated string or list.")

    return [item.lower() for item in items] if lowercase else items


class Settings(BaseSettings):
    """Application settings loaded from environment variables and ``.env``."""

    model_config = SettingsConfigDict(
        env_file=(str(REPO_ROOT / ".env"), ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_env: Literal["development", "test", "staging", "production"] = "development"
    database_url: str = Field(default=DEFAULT_DATABASE_URL)
    retention_days: int = Field(default=DEFAULT_RETENTION_DAYS, ge=0)
    max_upload_mb: int = Field(default=25, ge=1, le=500)
    max_segment_duration_ms: int = Field(default=60_000, ge=1_000, le=600_000)

    cors_origins: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: ["http://localhost:5173"]
    )
    allowed_languages: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: list(DEFAULT_ALLOWED_LANGUAGES)
    )
    allowed_audio_mime_types: Annotated[list[str], NoDecode] = Field(
        default_factory=lambda: list(DEFAULT_ALLOWED_AUDIO_MIME_TYPES)
    )

    rate_limit_enabled: bool = True
    rate_limit_per_minute: int = Field(default=60, ge=1)
    rate_limit_window_seconds: int = Field(default=60, ge=1)

    app_secret_key: SecretStr | None = Field(default=None)
    asr_provider: str = Field(default="local")
    asr_api_key: SecretStr | None = Field(default=None)
    mt_provider: str = Field(default="local")
    mt_api_key: SecretStr | None = Field(default=None)

    @field_validator("app_env", mode="before")
    @classmethod
    def _normalize_app_env(cls, value: Any) -> Any:
        if isinstance(value, str):
            cleaned = value.strip().lower()
            return cleaned or "development"
        return value

    @field_validator("database_url", mode="before")
    @classmethod
    def _normalize_database_url(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip() or DEFAULT_DATABASE_URL
        return value

    @field_validator("retention_days", mode="before")
    @classmethod
    def _normalize_retention_days(cls, value: Any) -> Any:
        if isinstance(value, str) and not value.strip():
            return DEFAULT_RETENTION_DAYS
        return value

    @field_validator("asr_provider", "mt_provider", mode="before")
    @classmethod
    def _normalize_provider(cls, value: Any) -> Any:
        if isinstance(value, str):
            return value.strip().lower() or "local"
        return value

    @field_validator("app_secret_key", "asr_api_key", "mt_api_key", mode="before")
    @classmethod
    def _normalize_blank_secret(cls, value: Any) -> Any:
        if isinstance(value, str) and not value.strip():
            return None
        return value

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _parse_cors_origins(cls, value: Any) -> list[str]:
        return _parse_string_list(value, field_name="CORS_ORIGINS")

    @field_validator("allowed_languages", mode="before")
    @classmethod
    def _parse_allowed_languages(cls, value: Any) -> list[str]:
        parsed = _parse_string_list(
            value, field_name="ALLOWED_LANGUAGES", lowercase=True
        )
        return parsed or list(DEFAULT_ALLOWED_LANGUAGES)

    @field_validator("allowed_audio_mime_types", mode="before")
    @classmethod
    def _parse_allowed_audio_mimes(cls, value: Any) -> list[str]:
        parsed = _parse_string_list(
            value, field_name="ALLOWED_AUDIO_MIME_TYPES", lowercase=True
        )
        return parsed or list(DEFAULT_ALLOWED_AUDIO_MIME_TYPES)

    @model_validator(mode="after")
    def validate_required_secrets(self) -> Self:
        """Fail fast at startup when required secrets or CORS rules are violated."""
        if "*" in self.cors_origins:
            raise ConfigurationError(
                "Wildcard CORS origin '*' is not allowed; specify explicit origins."
            )

        if self.app_env != "test":
            missing: list[str] = []
            if not _has_secret(self.app_secret_key):
                missing.append("APP_SECRET_KEY")
            if self.asr_provider not in LOCAL_ONLY_PROVIDERS and not _has_secret(
                self.asr_api_key
            ):
                missing.append("ASR_API_KEY")
            if self.mt_provider not in LOCAL_ONLY_PROVIDERS and not _has_secret(
                self.mt_api_key
            ):
                missing.append("MT_API_KEY")

            if missing:
                raise ConfigurationError(
                    "Missing required secret configuration: "
                    f"{', '.join(missing)}. Set them in environment variables or .env."
                )

        if self.app_env in ("staging", "production"):
            assert self.app_secret_key is not None
            secret_value = self.app_secret_key.get_secret_value().strip()
            if len(secret_value) < 16 or secret_value.lower().startswith(
                PLACEHOLDER_SECRET_PREFIXES
            ):
                raise ConfigurationError(
                    "APP_SECRET_KEY must be at least 16 characters and not a "
                    "placeholder value in staging/production."
                )

        return self

    @property
    def max_upload_bytes(self) -> int:
        """Maximum audio chunk upload size in bytes."""
        return self.max_upload_mb * 1024 * 1024

    def masked_database_url(self) -> str:
        """Return the database URL with any password redacted."""
        try:
            return make_url(self.database_url).render_as_string(hide_password=True)
        except Exception:
            return "<redacted>"

    def __repr_args__(self) -> Iterable[tuple[str | None, Any]]:
        """Redact database credentials whenever Settings is converted to string/repr."""
        for key, value in super().__repr_args__():
            if key == "database_url":
                yield key, self.masked_database_url()
            else:
                yield key, value

    def public_summary(self) -> dict[str, object]:
        """Return non-sensitive startup metadata safe for structured logs."""
        return {
            "app_env": self.app_env,
            "database_url": self.masked_database_url(),
            "retention_days": self.retention_days,
            "max_upload_mb": self.max_upload_mb,
            "max_segment_duration_ms": self.max_segment_duration_ms,
            "cors_origins": list(self.cors_origins),
            "allowed_languages": list(self.allowed_languages),
            "rate_limit_enabled": self.rate_limit_enabled,
            "rate_limit_per_minute": self.rate_limit_per_minute,
            "asr_provider": self.asr_provider,
            "mt_provider": self.mt_provider,
            "has_app_secret_key": _has_secret(self.app_secret_key),
            "has_asr_api_key": _has_secret(self.asr_api_key),
            "has_mt_api_key": _has_secret(self.mt_api_key),
        }


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return cached validated application settings."""
    return Settings()


def reset_settings_cache() -> None:
    """Clear the cached Settings instance (useful for isolated tests)."""
    get_settings.cache_clear()
