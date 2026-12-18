"""Application settings, loaded from environment variables (and a .env file in dev)."""

from functools import lru_cache
from pathlib import Path
from typing import Annotated, Literal

from pydantic import Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, NoDecode, SettingsConfigDict

_REPO_ROOT = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=(_REPO_ROOT / ".env", ".env"),
        env_file_encoding="utf-8-sig",
        extra="ignore",
    )

    environment: Literal["development", "test", "production"] = "development"
    log_level: str = "INFO"

    database_url: str = "postgresql+asyncpg://careflow:change-me-local-only@localhost:5434/careflow"
    test_database_url: str = (
        "postgresql+asyncpg://careflow:change-me-local-only@localhost:5434/careflow_test"
    )

    jwt_secret: str = Field(min_length=32)
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 60
    cookie_name: str = "careflow_session"
    cookie_secure: bool = False
    cors_origins: Annotated[list[str], NoDecode] = ["http://localhost:3000"]

    agency_timezone: str = "America/New_York"
    # Local-demo default for synthetic seed accounts only; override via SEED_USER_PASSWORD.
    seed_user_password: str = "CareFlowDemo!2026"  # noqa: S105

    # Default provider for agents whose config says "default": "mock" (free, deterministic,
    # labelled simulated) or "gemini" (real calls; needs GOOGLE_API_KEY).
    llm_provider: Literal["mock", "gemini"] = "mock"
    google_api_key: SecretStr | None = None
    gemini_model: str = "gemini-3.8-flash"
    llm_timeout_seconds: float = 45.0
    llm_max_attempts: int = 3  # bounded retries for provider errors / invalid structured output
    max_workflow_iterations: int = 4  # max clarification rounds before escalating to a human
    tool_timeout_seconds: float = 10.0

    @field_validator("cors_origins", mode="before")
    @classmethod
    def _split_origins(cls, v: object) -> object:
        if isinstance(v, str) and not v.startswith("["):
            return [o.strip() for o in v.split(",") if o.strip()]
        return v


@lru_cache
def get_settings() -> Settings:
    return Settings()
