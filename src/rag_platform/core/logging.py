"""Structured, framework-independent logging for the application package."""

from __future__ import annotations

import json
import logging
import math
import re
from collections.abc import Iterator, Mapping
from contextlib import contextmanager
from contextvars import ContextVar, Token
from datetime import datetime, timezone
from typing import TYPE_CHECKING, TextIO

from rag_platform.core.errors import ApplicationError

if TYPE_CHECKING:
    from rag_platform.core.config import Settings


_CORRELATION_ID: ContextVar[str | None] = ContextVar("rag_correlation_id", default=None)
_EVENT_PATTERN = re.compile(r"^[a-z][a-z0-9_.-]{0,63}$")
_RESERVED_EXCEPTION_FIELDS = frozenset({"exception_type", "error_code", "error_category"})

APPROVED_STRUCTURED_FIELDS = frozenset(
    {
        "component",
        "operation",
        "status",
        "error_code",
        "error_category",
        "exception_type",
        "stage",
        "provider",
        "model",
        "duration_ms",
        "job_id",
        "execution_id",
        "retryable",
    }
)


def set_correlation_id(correlation_id: str) -> Token[str | None]:
    """Set the current context's correlation ID and return its reset token.

    IDs are restricted to short identifier characters so free-form content is
    not accidentally placed in this always-emitted log field.
    """
    if not 1 <= len(correlation_id) <= 128 or not re.fullmatch(r"[A-Za-z0-9._:-]+", correlation_id):
        raise ValueError("Correlation ID must be 1-128 identifier characters.")
    return _CORRELATION_ID.set(correlation_id)


def get_correlation_id() -> str | None:
    """Return the current context's correlation ID, if one is set."""
    return _CORRELATION_ID.get()


def reset_correlation_id(token: Token[str | None]) -> None:
    """Restore the correlation ID value that preceded ``token``."""
    _CORRELATION_ID.reset(token)


@contextmanager
def correlation_id_context(correlation_id: str) -> Iterator[None]:
    """Set a correlation ID for a scope and restore the previous value on exit."""
    token = set_correlation_id(correlation_id)
    try:
        yield
    finally:
        reset_correlation_id(token)


def _safe_metadata_value(value: object) -> bool:
    if isinstance(value, float):
        return math.isfinite(value)
    return isinstance(value, (str, int, bool))


class _CorrelationIdFilter(logging.Filter):
    def filter(self, record: logging.LogRecord) -> bool:
        record.correlation_id = get_correlation_id()
        return True


class JsonLogFormatter(logging.Formatter):
    """Format package logs as JSON using only fixed and approved fields.

    Callers must use static event messages and must not put secrets, prompts,
    document content, or other sensitive values in messages or approved
    metadata. Arbitrary extra fields and exception information are omitted.
    """

    def format(self, record: logging.LogRecord) -> str:
        timestamp = datetime.fromtimestamp(record.created, tz=timezone.utc)
        message = self._event_message(record)
        payload: dict[str, object] = {
            "timestamp": timestamp.isoformat(timespec="milliseconds").replace("+00:00", "Z"),
            "severity": record.levelname,
            "logger": record.name,
            "message": message,
            "correlation_id": getattr(record, "correlation_id", None),
        }

        for field in APPROVED_STRUCTURED_FIELDS:
            value = getattr(record, field, None)
            if value is not None and _safe_metadata_value(value):
                payload[field] = value

        return json.dumps(payload, ensure_ascii=False, separators=(",", ":"), allow_nan=False)

    @staticmethod
    def _event_message(record: logging.LogRecord) -> str:
        # Do not interpolate arbitrary logging arguments into structured output.
        if record.args or not isinstance(record.msg, str):
            return "unstructured_message_redacted"
        if not _EVENT_PATTERN.fullmatch(record.msg):
            return "unstructured_message_redacted"
        return record.msg


class _StructuredStreamHandler(logging.StreamHandler[TextIO]):
    """Marker type for the handler owned by ``setup_logging``."""


def setup_logging(settings: Settings | None = None) -> None:
    """Configure the ``rag_platform`` logger hierarchy with one JSON handler."""
    if settings is None:
        from rag_platform.core.config import get_settings

        settings = get_settings()

    package_logger = logging.getLogger("rag_platform")
    package_logger.setLevel(getattr(logging, settings.log_level.value))
    package_logger.propagate = False

    owned_handlers = [
        handler
        for handler in package_logger.handlers
        if isinstance(handler, _StructuredStreamHandler)
    ]
    if owned_handlers:
        handler = owned_handlers[0]
        for duplicate in owned_handlers[1:]:
            package_logger.removeHandler(duplicate)
            duplicate.close()
    else:
        handler = _StructuredStreamHandler()
        package_logger.addHandler(handler)

    handler.setLevel(logging.NOTSET)
    handler.setFormatter(JsonLogFormatter())
    handler.filters.clear()
    handler.addFilter(_CorrelationIdFilter())


def log_exception(
    logger: logging.Logger,
    event: str,
    exception: BaseException,
    *,
    level: int = logging.ERROR,
    metadata: Mapping[str, object] | None = None,
) -> None:
    """Log a safe exception event without its message, cause, or traceback.

    Callers should invoke this once at the handling boundary. Re-raise or
    propagate the original exception normally; this helper never swallows it.
    Only allowlisted, explicitly safe metadata is emitted.
    """
    if not _EVENT_PATTERN.fullmatch(event):
        raise ValueError("Exception log event must be a static event identifier.")

    fields: dict[str, object] = {
        "exception_type": type(exception).__name__,
    }
    if isinstance(exception, ApplicationError):
        fields["error_code"] = exception.code
        fields["error_category"] = exception.category.value

    if metadata is not None:
        for name, value in metadata.items():
            if (
                name in APPROVED_STRUCTURED_FIELDS
                and name not in _RESERVED_EXCEPTION_FIELDS
                and _safe_metadata_value(value)
            ):
                fields[name] = value

    logger.log(level, event, extra=fields, exc_info=False, stack_info=False)
