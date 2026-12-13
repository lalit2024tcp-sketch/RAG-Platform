from collections.abc import Iterator

import pytest
from pydantic import ValidationError

from rag_platform.core.config import ApplicationEnvironment, LogLevel, Settings, get_settings


@pytest.fixture(autouse=True)
def clear_settings_cache(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    """Clear cached settings and isolate each test from external RAG_* values."""
    for name in (
        "RAG_APP_NAME",
        "RAG_ENVIRONMENT",
        "RAG_DEBUG",
        "RAG_API_HOST",
        "RAG_API_PORT",
        "RAG_LOG_LEVEL",
    ):
        monkeypatch.delenv(name, raising=False)
    get_settings.cache_clear()
    yield
    get_settings.cache_clear()


def test_default_configuration() -> None:
    settings = get_settings()

    assert settings.app_name == "Configurable RAG Platform"
    assert settings.environment is ApplicationEnvironment.LOCAL
    assert settings.debug is False
    assert settings.api_host == "127.0.0.1"
    assert settings.api_port == 8000
    assert settings.log_level is LogLevel.INFO


def test_environment_variable_overrides(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RAG_APP_NAME", "RAG Workbench")
    monkeypatch.setenv("RAG_ENVIRONMENT", "development")
    monkeypatch.setenv("RAG_DEBUG", "true")
    monkeypatch.setenv("RAG_API_HOST", "0.0.0.0")
    monkeypatch.setenv("RAG_API_PORT", "8081")
    monkeypatch.setenv("RAG_LOG_LEVEL", "DEBUG")

    settings = get_settings()

    assert settings.app_name == "RAG Workbench"
    assert settings.environment is ApplicationEnvironment.DEVELOPMENT
    assert settings.debug is True
    assert settings.api_host == "0.0.0.0"
    assert settings.api_port == 8081
    assert settings.log_level is LogLevel.DEBUG


def test_environment_and_log_level_values_are_case_insensitive(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv("RAG_ENVIRONMENT", "Production")
    monkeypatch.setenv("RAG_LOG_LEVEL", "info")

    settings = Settings()

    assert settings.environment is ApplicationEnvironment.PRODUCTION
    assert settings.log_level is LogLevel.INFO


def test_environment_values_are_parsed(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RAG_DEBUG", "false")
    monkeypatch.setenv("RAG_API_PORT", "9000")

    settings = Settings()

    assert settings.debug is False
    assert settings.api_port == 9000


@pytest.mark.parametrize(
    ("variable", "value", "field"),
    [
        ("RAG_ENVIRONMENT", "staging", "environment"),
        ("RAG_LOG_LEVEL", "TRACE", "log_level"),
    ],
)
def test_invalid_environment_and_log_level_are_rejected(
    monkeypatch: pytest.MonkeyPatch,
    variable: str,
    value: str,
    field: str,
) -> None:
    monkeypatch.setenv(variable, value)

    with pytest.raises(ValidationError) as error:
        Settings()

    assert field in str(error.value)


@pytest.mark.parametrize("value", ["0", "65536", "not-an-integer"])
def test_invalid_api_port_is_rejected(monkeypatch: pytest.MonkeyPatch, value: str) -> None:
    monkeypatch.setenv("RAG_API_PORT", value)

    with pytest.raises(ValidationError) as error:
        Settings()

    assert "api_port" in str(error.value)


@pytest.mark.parametrize("variable", ["RAG_APP_NAME", "RAG_API_HOST"])
def test_blank_string_settings_are_rejected(monkeypatch: pytest.MonkeyPatch, variable: str) -> None:
    monkeypatch.setenv(variable, "   ")

    with pytest.raises(ValidationError) as error:
        Settings()

    assert "must not be blank" in str(error.value)


def test_get_settings_returns_a_cached_instance(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("RAG_APP_NAME", "First Name")
    first = get_settings()

    monkeypatch.setenv("RAG_APP_NAME", "Second Name")
    second = get_settings()

    assert second is first
    assert second.app_name == "First Name"
