"""Typed environment configuration for the BriefReady API."""

from typing import Literal

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

from app.schemas.source import MAX_REQUEST_CHARS

AppEnv = Literal["development", "test", "production"]
LogLevel = Literal["DEBUG", "INFO", "WARNING", "ERROR"]


class Settings(BaseSettings):
    """Runtime settings loaded from environment variables (no secrets hardcoded)."""

    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_env: AppEnv = "development"
    log_level: LogLevel = "INFO"
    backend_host: str = "127.0.0.1"
    backend_port: int = Field(default=8000, ge=1, le=65535)

    # Comma-separated frontend origins; wildcard "*" is forbidden in production.
    allowed_origins: str = "http://127.0.0.1:5173,http://localhost:5173"

    # Request and processing safety bounds.
    max_request_chars: int = Field(default=MAX_REQUEST_CHARS, ge=1, le=MAX_REQUEST_CHARS)
    max_body_bytes: int = Field(default=131_072, ge=1024, le=1_048_576)
    request_timeout_seconds: float = Field(default=15.0, gt=0.0, le=60.0)
    max_concurrent_reviews: int = Field(default=4, ge=1, le=64)

    # Privacy boundary flags. Presidio remains disabled until verified & installed.
    privacy_scan_enabled: bool = True
    presidio_enabled: bool = False

    # Single-call LLM extraction configuration (provider-agnostic via env vars).
    # Supports "openai_compatible" (OpenAI, Gemini OpenAI endpoint, Groq, OpenRouter, etc.)
    # and "ollama" (local /api/generate). No fallback to phrase rules on failure.
    llm_provider: Literal["openai_compatible", "ollama"] = "openai_compatible"
    llm_base_url: str = "https://api.openai.com/v1"
    llm_api_key: str = ""
    llm_model: str = ""
    llm_timeout_seconds: float = Field(default=20.0, gt=0.0, le=60.0)

    # Legacy optional local-only Ollama settings (kept for backwards compatibility).
    enable_local_llm: bool = False
    ollama_base_url: str = "http://127.0.0.1:11434"
    ollama_model: str = ""

    @property
    def allowed_origins_list(self) -> list[str]:
        """Return parsed, non-empty origin strings with whitespace and trailing slashes trimmed."""
        return [
            origin.strip().rstrip("/")
            for origin in self.allowed_origins.split(",")
            if origin.strip().rstrip("/")
        ]

    @field_validator("allowed_origins")
    @classmethod
    def validate_origins_not_empty(cls, value: str) -> str:
        origins = [origin.strip() for origin in value.split(",") if origin.strip()]
        if not origins:
            raise ValueError("ALLOWED_ORIGINS must specify at least one explicit origin.")
        return value

    @model_validator(mode="after")
    def forbid_wildcard_cors_in_production(self) -> "Settings":
        if self.app_env == "production" and "*" in self.allowed_origins_list:
            raise ValueError("Wildcard CORS origin '*' is forbidden when APP_ENV=production.")
        return self


def get_settings() -> Settings:
    """Create a fresh Settings instance from the current environment."""
    return Settings()
