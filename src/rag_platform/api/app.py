"""FastAPI application factory and minimal HTTP foundation."""

from __future__ import annotations

import logging
import re
from collections.abc import Awaitable, Callable
from typing import cast
from uuid import uuid4

from fastapi import FastAPI, Request, Response, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse

from rag_platform.core.config import Settings, get_settings
from rag_platform.core.errors import ApplicationError, ErrorCategory
from rag_platform.core.logging import (
    log_exception,
    reset_correlation_id,
    set_correlation_id,
    setup_logging,
)

_CORRELATION_ID_HEADER = "X-Correlation-ID"
_CORRELATION_ID_PATTERN = re.compile(r"[A-Za-z0-9._:-]{1,128}")
_ERROR_STATUS_CODES = {
    ErrorCategory.VALIDATION: status.HTTP_422_UNPROCESSABLE_ENTITY,
    ErrorCategory.AUTHENTICATION_AUTHORIZATION: status.HTTP_403_FORBIDDEN,
    ErrorCategory.UNSUPPORTED_CAPABILITY: status.HTTP_422_UNPROCESSABLE_ENTITY,
    ErrorCategory.PROVIDER: status.HTTP_502_BAD_GATEWAY,
    ErrorCategory.STORAGE_PERSISTENCE: status.HTTP_500_INTERNAL_SERVER_ERROR,
    ErrorCategory.INTERNAL: status.HTTP_500_INTERNAL_SERVER_ERROR,
}
_LOGGER = logging.getLogger("rag_platform.api")


async def _application_error_handler(_request: Request, error: Exception) -> JSONResponse:
    application_error = cast(ApplicationError, error)
    response_status = _ERROR_STATUS_CODES[application_error.category]
    log_exception(
        _LOGGER,
        "application_error_handled",
        application_error,
        metadata={"status": response_status},
    )
    return JSONResponse(status_code=response_status, content=application_error.to_dict())


async def _request_validation_error_handler(_request: Request, _error: Exception) -> JSONResponse:
    return JSONResponse(
        status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
        content={
            "category": ErrorCategory.VALIDATION.value,
            "code": "request_validation_error",
            "message": "The request is invalid.",
        },
    )


async def _unexpected_exception_handler(_request: Request, error: Exception) -> JSONResponse:
    log_exception(_LOGGER, "unexpected_error_handled", error)
    return JSONResponse(
        status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
        content={
            "category": ErrorCategory.INTERNAL.value,
            "code": "internal_error",
            "message": "An internal error occurred.",
        },
    )


def _incoming_correlation_id(request: Request) -> str | None:
    values = [
        value for name, value in request.scope["headers"] if name.lower() == b"x-correlation-id"
    ]
    if len(values) != 1:
        return None

    try:
        candidate = values[0].decode("ascii")
    except UnicodeDecodeError:
        return None
    return candidate if _CORRELATION_ID_PATTERN.fullmatch(candidate) else None


def create_app(settings: Settings | None = None) -> FastAPI:
    """Build the API application using explicit or environment-based settings."""
    app_settings = settings if settings is not None else get_settings()
    setup_logging(app_settings)

    app = FastAPI(title=app_settings.app_name, debug=app_settings.debug)
    app.add_exception_handler(ApplicationError, _application_error_handler)
    app.add_exception_handler(RequestValidationError, _request_validation_error_handler)
    app.add_exception_handler(Exception, _unexpected_exception_handler)

    @app.middleware("http")
    async def correlation_id_middleware(
        request: Request,
        call_next: Callable[[Request], Awaitable[Response]],
    ) -> Response:
        correlation_id = _incoming_correlation_id(request) or str(uuid4())
        try:
            token = set_correlation_id(correlation_id)
        except ValueError:
            correlation_id = str(uuid4())
            token = set_correlation_id(correlation_id)

        try:
            try:
                response = await call_next(request)
            except Exception as error:
                # Handle unexpected failures here so the response also receives
                # the request ID before the ContextVar is reset.
                response = await _unexpected_exception_handler(request, error)
            response.headers[_CORRELATION_ID_HEADER] = correlation_id
            return response
        finally:
            reset_correlation_id(token)

    @app.get("/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    return app
