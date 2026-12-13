import json
import logging
from collections.abc import Iterator
from io import StringIO
from uuid import UUID

import pytest
from fastapi.testclient import TestClient
from pydantic import BaseModel

from rag_platform.api.app import create_app
from rag_platform.core.config import LogLevel, Settings
from rag_platform.core.errors import ApplicationError, ErrorCategory
from rag_platform.core.logging import (
    _StructuredStreamHandler,
    get_correlation_id,
)


class _ValidationPayload(BaseModel):
    quantity: int


@pytest.fixture(autouse=True)
def restore_logging_state() -> Iterator[None]:
    package_logger = logging.getLogger("rag_platform")
    root_logger = logging.getLogger()
    original_package_handlers = list(package_logger.handlers)
    original_package_level = package_logger.level
    original_package_propagate = package_logger.propagate
    original_root_handlers = list(root_logger.handlers)
    original_root_level = root_logger.level

    for handler in original_package_handlers:
        if isinstance(handler, _StructuredStreamHandler):
            package_logger.removeHandler(handler)

    try:
        yield
    finally:
        for handler in list(package_logger.handlers):
            if isinstance(handler, _StructuredStreamHandler):
                package_logger.removeHandler(handler)
                handler.close()
        for handler in original_package_handlers:
            if handler not in package_logger.handlers:
                package_logger.addHandler(handler)
        package_logger.setLevel(original_package_level)
        package_logger.propagate = original_package_propagate
        root_logger.handlers[:] = original_root_handlers
        root_logger.setLevel(original_root_level)


def _structured_handler() -> _StructuredStreamHandler:
    return next(
        handler
        for handler in logging.getLogger("rag_platform").handlers
        if isinstance(handler, _StructuredStreamHandler)
    )


def _new_uuid(value: str, rejected: tuple[str, ...] = ()) -> None:
    parsed = UUID(value)
    assert str(parsed) == value
    assert value not in rejected


def test_create_app_uses_cached_settings_when_not_supplied(monkeypatch: pytest.MonkeyPatch) -> None:
    settings = Settings(app_name="Environment Settings", debug=True)
    monkeypatch.setattr("rag_platform.api.app.get_settings", lambda: settings)

    app = create_app()

    assert app.title == "Environment Settings"
    assert app.debug is True


def test_create_app_uses_supplied_settings() -> None:
    settings = Settings(app_name="Explicit Settings", debug=True)

    app = create_app(settings)

    assert app.title == "Explicit Settings"
    assert app.debug is True


def test_repeated_app_creation_reuses_one_structured_handler() -> None:
    settings = Settings(log_level=LogLevel.WARNING)

    first_app = create_app(settings)
    first_handler = _structured_handler()
    second_app = create_app(settings)
    structured_handlers = [
        handler
        for handler in logging.getLogger("rag_platform").handlers
        if isinstance(handler, _StructuredStreamHandler)
    ]

    assert first_app is not second_app
    assert structured_handlers == [first_handler]
    assert logging.getLogger("rag_platform").level == logging.WARNING


def test_app_creation_does_not_modify_root_logger() -> None:
    root_logger = logging.getLogger()
    original_handlers = list(root_logger.handlers)
    original_level = root_logger.level

    create_app(Settings(log_level=LogLevel.DEBUG))

    assert root_logger.handlers == original_handlers
    assert root_logger.level == original_level


def test_health_endpoint_returns_exact_response() -> None:
    client = TestClient(create_app(Settings()))

    response = client.get("/health")

    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_valid_incoming_correlation_id_is_available_and_returned() -> None:
    app = create_app(Settings())

    @app.get("/correlation")
    async def correlation() -> dict[str, str | None]:
        return {"correlation_id": get_correlation_id()}

    with TestClient(app) as client:
        response = client.get("/correlation", headers={"X-Correlation-ID": "request-123"})

    assert response.json() == {"correlation_id": "request-123"}
    assert response.headers["X-Correlation-ID"] == "request-123"
    assert get_correlation_id() is None


@pytest.mark.parametrize(
    "headers",
    [
        [],
        [("X-Correlation-ID", "bad value")],
        [("X-Correlation-ID", "")],
        [("X-Correlation-ID", "a" * 129)],
        [("X-Correlation-ID", "first-id"), ("X-Correlation-ID", "second-id")],
    ],
    ids=["missing", "invalid-character", "empty", "oversized", "duplicate"],
)
def test_invalid_or_missing_correlation_id_is_replaced(headers: list[tuple[str, str]]) -> None:
    app = create_app(Settings())

    @app.get("/correlation")
    async def correlation() -> dict[str, str | None]:
        return {"correlation_id": get_correlation_id()}

    rejected_values = tuple(value for _, value in headers)
    with TestClient(app) as client:
        response = client.get("/correlation", headers=headers)

    effective_id = response.headers["X-Correlation-ID"]
    _new_uuid(effective_id, rejected_values)
    assert response.json() == {"correlation_id": effective_id}
    assert get_correlation_id() is None


def test_correlation_id_is_reset_after_errors_and_not_inherited() -> None:
    app = create_app(Settings())

    @app.get("/application-error")
    async def application_error() -> None:
        raise ApplicationError("A safe message.", category=ErrorCategory.VALIDATION)

    @app.get("/unexpected-error")
    async def unexpected_error() -> None:
        raise RuntimeError("private exception text")

    @app.get("/correlation")
    async def correlation() -> dict[str, str | None]:
        return {"correlation_id": get_correlation_id()}

    with TestClient(app) as client:
        application_response = client.get(
            "/application-error", headers={"X-Correlation-ID": "application-id"}
        )
        assert get_correlation_id() is None

        unexpected_response = client.get(
            "/unexpected-error", headers={"X-Correlation-ID": "unexpected-id"}
        )
        assert get_correlation_id() is None

        next_response = client.get("/correlation")

    assert application_response.headers["X-Correlation-ID"] == "application-id"
    assert unexpected_response.headers["X-Correlation-ID"] == "unexpected-id"
    assert next_response.json()["correlation_id"] == next_response.headers["X-Correlation-ID"]
    assert next_response.headers["X-Correlation-ID"] not in {"application-id", "unexpected-id"}
    _new_uuid(next_response.headers["X-Correlation-ID"])
    assert get_correlation_id() is None


@pytest.mark.parametrize(
    ("category", "expected_status"),
    [
        (ErrorCategory.VALIDATION, 422),
        (ErrorCategory.AUTHENTICATION_AUTHORIZATION, 403),
        (ErrorCategory.UNSUPPORTED_CAPABILITY, 422),
        (ErrorCategory.PROVIDER, 502),
        (ErrorCategory.STORAGE_PERSISTENCE, 500),
        (ErrorCategory.INTERNAL, 500),
    ],
)
def test_application_error_mapping_and_safe_logging(
    category: ErrorCategory,
    expected_status: int,
) -> None:
    app = create_app(Settings())
    error = ApplicationError(
        "A safe public message.",
        category=category,
        code="operation_failed",
        details={"field": "name"},
        diagnostic_details={"secret": "diagnostic-secret"},
    )
    cause = ValueError("cause-secret")
    error.__cause__ = cause

    @app.get("/application-error")
    async def raise_application_error() -> None:
        raise error

    handler = _structured_handler()
    original_stream = handler.stream
    log_stream = StringIO()
    handler.setStream(log_stream)
    try:
        with TestClient(app) as client:
            response = client.get(
                "/application-error", headers={"X-Correlation-ID": "error-request"}
            )
    finally:
        handler.setStream(original_stream)

    assert response.status_code == expected_status
    assert response.json() == error.to_dict()
    assert response.json()["details"] == {"field": "name"}
    assert response.headers["X-Correlation-ID"] == "error-request"
    rendered_logs = log_stream.getvalue()
    records = [json.loads(line) for line in rendered_logs.splitlines()]
    assert len(records) == 1
    assert records[0]["message"] == "application_error_handled"
    assert records[0]["error_category"] == category.value
    assert "diagnostic-secret" not in rendered_logs
    assert "cause-secret" not in rendered_logs
    assert "Traceback" not in rendered_logs


def test_request_validation_error_is_normalized_without_input_leakage() -> None:
    app = create_app(Settings())

    @app.post("/validate")
    async def validate(payload: _ValidationPayload) -> dict[str, int]:
        return {"quantity": payload.quantity}

    with TestClient(app) as client:
        response = client.post(
            "/validate",
            json={"quantity": "submitted-private-value"},
            headers={"X-Correlation-ID": "validation-request"},
        )

    assert response.status_code == 422
    assert response.json() == {
        "category": "validation",
        "code": "request_validation_error",
        "message": "The request is invalid.",
    }
    assert response.headers["X-Correlation-ID"] == "validation-request"
    assert "submitted-private-value" not in response.text
    assert "input" not in response.text
    assert "traceback" not in response.text.lower()


def test_unexpected_exception_returns_safe_response_and_logs_once() -> None:
    app = create_app(Settings())
    private_message = "private-token-value"
    private_cause = "private-cause-value"

    @app.get("/unexpected-error")
    async def unexpected_error() -> None:
        try:
            raise ValueError(private_cause)
        except ValueError as cause:
            raise RuntimeError(private_message) from cause

    handler = _structured_handler()
    original_stream = handler.stream
    log_stream = StringIO()
    handler.setStream(log_stream)
    try:
        with TestClient(app) as client:
            response = client.get(
                "/unexpected-error", headers={"X-Correlation-ID": "unexpected-request"}
            )
    finally:
        handler.setStream(original_stream)

    assert response.status_code == 500
    assert response.json() == {
        "category": "internal",
        "code": "internal_error",
        "message": "An internal error occurred.",
    }
    assert response.headers["X-Correlation-ID"] == "unexpected-request"
    assert private_message not in response.text
    assert private_cause not in response.text
    assert "Traceback" not in response.text

    rendered_logs = log_stream.getvalue()
    records = [json.loads(line) for line in rendered_logs.splitlines()]
    assert len(records) == 1
    assert records[0]["message"] == "unexpected_error_handled"
    assert private_message not in rendered_logs
    assert private_cause not in rendered_logs
    assert "Traceback" not in rendered_logs


def test_logging_configuration_uses_settings_without_duplicate_handlers() -> None:
    root_logger = logging.getLogger()
    original_root_handlers = list(root_logger.handlers)
    original_root_level = root_logger.level

    app = create_app(Settings(log_level=LogLevel.ERROR))
    assert app is not None

    package_logger = logging.getLogger("rag_platform")
    root_logger = logging.getLogger()
    assert package_logger.level == logging.ERROR
    assert (
        len(
            [
                handler
                for handler in package_logger.handlers
                if isinstance(handler, _StructuredStreamHandler)
            ]
        )
        == 1
    )
    assert root_logger.handlers == original_root_handlers
    assert root_logger.level == original_root_level
