import asyncio
import json
import logging
from collections.abc import Iterator
from datetime import datetime, timedelta
from io import StringIO

import pytest

from rag_platform.core.config import LogLevel, Settings
from rag_platform.core.errors import ApplicationError, ErrorCategory
from rag_platform.core.logging import (
    JsonLogFormatter,
    _StructuredStreamHandler,
    correlation_id_context,
    get_correlation_id,
    log_exception,
    reset_correlation_id,
    set_correlation_id,
    setup_logging,
)


@pytest.fixture
def configured_logger() -> Iterator[tuple[logging.Logger, StringIO, _StructuredStreamHandler]]:
    package_logger = logging.getLogger("rag_platform")
    original_handlers = list(package_logger.handlers)
    original_level = package_logger.level
    original_propagate = package_logger.propagate
    for handler in original_handlers:
        if isinstance(handler, _StructuredStreamHandler):
            package_logger.removeHandler(handler)

    setup_logging(Settings(log_level=LogLevel.DEBUG))
    handler = next(
        handler
        for handler in package_logger.handlers
        if isinstance(handler, _StructuredStreamHandler)
    )
    original_stream = handler.stream
    stream = StringIO()
    handler.setStream(stream)

    try:
        yield package_logger, stream, handler
    finally:
        handler.setStream(original_stream)
        package_logger.removeHandler(handler)
        handler.close()
        for original_handler in original_handlers:
            if original_handler not in package_logger.handlers:
                package_logger.addHandler(original_handler)
        package_logger.setLevel(original_level)
        package_logger.propagate = original_propagate


def test_setup_logging_uses_settings_without_reconfiguring_root_logger() -> None:
    package_logger = logging.getLogger("rag_platform")
    root_logger = logging.getLogger()
    original_root_level = root_logger.level
    original_root_handlers = list(root_logger.handlers)
    original_package_level = package_logger.level
    original_package_propagate = package_logger.propagate
    original_handlers = list(package_logger.handlers)

    try:
        setup_logging(Settings(log_level=LogLevel.WARNING))

        assert package_logger.level == logging.WARNING
        assert any(isinstance(h, _StructuredStreamHandler) for h in package_logger.handlers)
        assert root_logger.level == original_root_level
        assert root_logger.handlers == original_root_handlers
    finally:
        for handler in list(package_logger.handlers):
            if isinstance(handler, _StructuredStreamHandler) and handler not in original_handlers:
                package_logger.removeHandler(handler)
                handler.close()
        package_logger.setLevel(original_package_level)
        package_logger.propagate = original_package_propagate


def test_repeated_setup_reuses_one_package_handler() -> None:
    package_logger = logging.getLogger("rag_platform")
    original_level = package_logger.level
    original_propagate = package_logger.propagate
    original_handlers = list(package_logger.handlers)
    try:
        setup_logging(Settings(log_level=LogLevel.INFO))
        first = next(h for h in package_logger.handlers if isinstance(h, _StructuredStreamHandler))
        setup_logging(Settings(log_level=LogLevel.DEBUG))
        owned = [h for h in package_logger.handlers if isinstance(h, _StructuredStreamHandler)]

        assert owned == [first]
        assert package_logger.level == logging.DEBUG
        assert isinstance(first.formatter, JsonLogFormatter)
    finally:
        for handler in list(package_logger.handlers):
            if isinstance(handler, _StructuredStreamHandler) and handler not in original_handlers:
                package_logger.removeHandler(handler)
                handler.close()
        package_logger.setLevel(original_level)
        package_logger.propagate = original_propagate


@pytest.mark.parametrize(
    ("configured_level", "expected_level"),
    [(LogLevel.DEBUG, logging.DEBUG), (LogLevel.ERROR, logging.ERROR)],
)
def test_configured_severity_level_is_respected(
    configured_level: LogLevel, expected_level: int
) -> None:
    package_logger = logging.getLogger("rag_platform")
    original_level = package_logger.level
    original_propagate = package_logger.propagate
    original_handlers = list(package_logger.handlers)
    try:
        setup_logging(Settings(log_level=configured_level))
        assert package_logger.getEffectiveLevel() == expected_level
    finally:
        for handler in list(package_logger.handlers):
            if isinstance(handler, _StructuredStreamHandler) and handler not in original_handlers:
                package_logger.removeHandler(handler)
                handler.close()
        package_logger.setLevel(original_level)
        package_logger.propagate = original_propagate


def test_structured_output_contains_required_fields_and_utc_timestamp(
    configured_logger: tuple[logging.Logger, StringIO, _StructuredStreamHandler],
) -> None:
    logger, stream, _ = configured_logger
    with correlation_id_context("request-123"):
        logger.getChild("api").info(
            "request_completed",
            extra={"component": "api", "status": "success", "duration_ms": 12.5},
        )

    payload = json.loads(stream.getvalue())
    timestamp = datetime.fromisoformat(payload["timestamp"].replace("Z", "+00:00"))

    assert payload["severity"] == "INFO"
    assert payload["logger"] == "rag_platform.api"
    assert payload["message"] == "request_completed"
    assert payload["correlation_id"] == "request-123"
    assert payload["component"] == "api"
    assert payload["status"] == "success"
    assert payload["duration_ms"] == 12.5
    assert timestamp.tzinfo is not None
    assert timestamp.utcoffset() == timedelta(0)


def test_formatter_omits_unapproved_metadata_and_interpolated_messages(
    configured_logger: tuple[logging.Logger, StringIO, _StructuredStreamHandler],
) -> None:
    logger, stream, _ = configured_logger
    logger.info(
        "query_completed",
        extra={
            "component": "retrieval",
            "api_key": "secret-api-key",
            "prompt": "private prompt text",
            "diagnostic_details": {"password": "secret-password"},
            "provider_response": "private response body",
        },
    )
    logger.info("user input: %s", "private document content")

    records = [json.loads(line) for line in stream.getvalue().splitlines()]
    rendered = stream.getvalue()

    assert records[0]["component"] == "retrieval"
    assert "api_key" not in records[0]
    assert "prompt" not in records[0]
    assert "diagnostic_details" not in records[0]
    assert "provider_response" not in records[0]
    assert records[1]["message"] == "unstructured_message_redacted"
    for sensitive_value in (
        "secret-api-key",
        "private prompt text",
        "secret-password",
        "private response body",
        "private document content",
    ):
        assert sensitive_value not in rendered


def test_correlation_id_set_get_and_reset() -> None:
    assert get_correlation_id() is None

    token = set_correlation_id("request-1")
    assert get_correlation_id() == "request-1"

    reset_correlation_id(token)
    assert get_correlation_id() is None


def test_nested_correlation_contexts_restore_previous_value() -> None:
    with correlation_id_context("outer-id"):
        assert get_correlation_id() == "outer-id"
        with correlation_id_context("inner-id"):
            assert get_correlation_id() == "inner-id"
        assert get_correlation_id() == "outer-id"
    assert get_correlation_id() is None


def test_correlation_context_restores_value_after_exception() -> None:
    with correlation_id_context("parent-id"):
        with pytest.raises(RuntimeError):
            with correlation_id_context("child-id"):
                raise RuntimeError("failure")
        assert get_correlation_id() == "parent-id"
    assert get_correlation_id() is None


def test_correlation_ids_are_isolated_between_async_tasks() -> None:
    async def read_in_task(correlation_id: str) -> str | None:
        with correlation_id_context(correlation_id):
            await asyncio.sleep(0)
            return get_correlation_id()

    async def run_tasks() -> tuple[str | None, str | None, str | None]:
        with correlation_id_context("parent-id"):
            first, second = await asyncio.gather(
                read_in_task("task-one"),
                read_in_task("task-two"),
            )
            return first, second, get_correlation_id()

    assert asyncio.run(run_tasks()) == ("task-one", "task-two", "parent-id")
    assert get_correlation_id() is None


def test_log_exception_omits_exception_text_and_traceback(
    configured_logger: tuple[logging.Logger, StringIO, _StructuredStreamHandler],
) -> None:
    logger, stream, _ = configured_logger
    exception = RuntimeError("provider response contains private token")

    log_exception(logger, "provider_call_failed", exception)

    payload = json.loads(stream.getvalue())
    assert payload["message"] == "provider_call_failed"
    assert payload["severity"] == "ERROR"
    assert payload["exception_type"] == "RuntimeError"
    assert "private token" not in stream.getvalue()
    assert "Traceback" not in stream.getvalue()


def test_log_exception_records_safe_application_error_code_and_category(
    configured_logger: tuple[logging.Logger, StringIO, _StructuredStreamHandler],
) -> None:
    logger, stream, _ = configured_logger
    exception = ApplicationError(
        "A safe message.",
        category=ErrorCategory.PROVIDER,
        code="provider_unavailable",
        diagnostic_details={"api_key": "secret-key"},
    )

    log_exception(logger, "provider_unavailable", exception)

    payload = json.loads(stream.getvalue())
    assert payload["error_code"] == "provider_unavailable"
    assert payload["error_category"] == "provider"
    assert "secret-key" not in stream.getvalue()


def test_log_exception_does_not_swallow_or_serialize_chained_cause(
    configured_logger: tuple[logging.Logger, StringIO, _StructuredStreamHandler],
) -> None:
    logger, stream, _ = configured_logger
    cause = ValueError("private lower-level text")

    with pytest.raises(RuntimeError) as error_info:
        try:
            raise cause
        except ValueError as exc:
            log_exception(logger, "operation_failed", exc)
            raise RuntimeError("operation failed") from exc

    assert error_info.value.__cause__ is cause
    assert "private lower-level text" not in stream.getvalue()
