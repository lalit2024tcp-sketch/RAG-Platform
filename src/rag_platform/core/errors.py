"""Framework-independent application errors and shared error categories."""

from collections.abc import Mapping
from enum import StrEnum
from typing import TypeAlias


class ErrorCategory(StrEnum):
    """Stable categories from the shared application error contract."""

    VALIDATION = "validation"
    AUTHENTICATION_AUTHORIZATION = "authentication_authorization"
    UNSUPPORTED_CAPABILITY = "unsupported_capability"
    PROVIDER = "provider"
    STORAGE_PERSISTENCE = "storage_persistence"
    INTERNAL = "internal"


SafeDetailValue: TypeAlias = str | int | float | bool | None


class ApplicationError(Exception):
    """An application error with separate public and internal details.

    ``details`` must contain only explicitly safe, user-facing values.
    ``diagnostic_details`` is internal-only and is never included by
    :meth:`to_dict`.
    """

    def __init__(
        self,
        message: str = "An application error occurred.",
        *,
        category: ErrorCategory = ErrorCategory.INTERNAL,
        code: str = "application_error",
        details: Mapping[str, SafeDetailValue] | None = None,
        diagnostic_details: Mapping[str, object] | None = None,
    ) -> None:
        if not code.strip():
            raise ValueError("Error code must not be blank.")
        if not message.strip():
            raise ValueError("User-facing error message must not be blank.")
        if not isinstance(category, ErrorCategory):
            raise TypeError("category must be an ErrorCategory value.")

        super().__init__(message)
        self.category = category
        self.code = code
        self.message = message
        self.details = dict(details) if details is not None else None
        self.diagnostic_details = (
            dict(diagnostic_details) if diagnostic_details is not None else None
        )

    def to_dict(self) -> dict[str, object]:
        """Return the safe, transport-neutral error representation."""
        result: dict[str, object] = {
            "category": self.category.value,
            "code": self.code,
            "message": self.message,
        }
        if self.details is not None:
            result["details"] = dict(self.details)
        return result
