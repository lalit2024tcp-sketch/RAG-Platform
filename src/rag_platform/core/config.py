"""Environment-based application settings."""

from enum import Enum
from functools import lru_cache

from pydantic import Field, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class ApplicationEnvironment(str, Enum):
    """Supported application environments."""

    LOCAL = "local"
    DEVELOPMENT = "development"
    TEST = "test"
    PRODUCTION = "production"


class LogLevel(str, Enum):
    """Supported application log levels."""

    DEBUG = "DEBUG"
    INFO = "INFO"
    WARNING = "WARNING"
    ERROR = "ERROR"
    CRITICAL = "CRITICAL"


class Settings(BaseSettings):
    """Validated application settings loaded from the environment."""

    model_config = SettingsConfigDict(env_prefix="RAG_", case_sensitive=False)

    app_name: str = "Configurable RAG Platform"
    environment: ApplicationEnvironment = ApplicationEnvironment.LOCAL
    debug: bool = False
    api_host: str = "127.0.0.1"
    api_port: int = Field(default=8000, ge=1, le=65535)
    log_level: LogLevel = LogLevel.INFO

    @field_validator("environment", mode="before")
    @classmethod
    def normalize_environment(cls, value: object) -> object:
        """Normalize environment names case-insensitively before enum validation."""
        return value.casefold() if isinstance(value, str) else value

    @field_validator("log_level", mode="before")
    @classmethod
    def normalize_log_level(cls, value: object) -> object:
        """Normalize log-level names case-insensitively before enum validation."""
        return value.upper() if isinstance(value, str) else value

    @field_validator("app_name", "api_host")
    @classmethod
    def require_nonblank(cls, value: str) -> str:
        """Trim string settings and reject values containing only whitespace."""
        normalized = value.strip()
        if not normalized:
            raise ValueError("must not be blank")
        return normalized


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    """Return the process-wide cached application settings."""
    return Settings()
