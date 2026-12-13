"""Framework-independent application errors and shared error categories."""

import math
import re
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
_ERROR_CODE_PATTERN = re.compile(r"^[a-z][a-z0-9_]{0,63}$")


class ApplicationError(Exception):
    """An application error with separate public and internal details.

    ``details`` must contain only explicitly safe, user-facing values.
    ``diagnostic_details`` is internal-only and is never included by
    :meth:`to_dict`. Error codes use 1-64 lowercase snake_case characters,
    starting with a letter.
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
        if not isinstance(message, str):
            raise TypeError("User-facing error message must be a string.")
        if not isinstance(code, str):
            raise TypeError("Error code must be a string.")
        if not code.strip():
            raise ValueError("Error code must not be blank.")
        if not message.strip():
            raise ValueError("User-facing error message must not be blank.")
        if not _ERROR_CODE_PATTERN.fullmatch(code):
            raise ValueError(
                "Error code must use 1-64 lowercase snake_case characters and start with a letter."
            )
        if not isinstance(category, ErrorCategory):
            raise TypeError("category must be an ErrorCategory value.")

        safe_details = self._validate_details(details)
        super().__init__(message)
        self.category = category
        self.code = code
        self.message = message
        self.details = safe_details
        self.diagnostic_details = (
            dict(diagnostic_details) if diagnostic_details is not None else None
        )

    @staticmethod
    def _validate_details(
        details: Mapping[str, SafeDetailValue] | None,
    ) -> dict[str, SafeDetailValue] | None:
        if details is None:
            return None
        if not isinstance(details, Mapping):
            raise TypeError("Public error details must be a mapping.")

        validated: dict[str, SafeDetailValue] = {}
        for key, value in details.items():
            if not isinstance(key, str):
                raise TypeError("Public error detail keys must be strings.")
            if value is None:
                validated[key] = value
            elif type(value) in (str, int, bool):
                validated[key] = value
            elif type(value) is float:
                if not math.isfinite(value):
                    raise ValueError("Public error detail floats must be finite.")
                validated[key] = value
            else:
                raise TypeError(
                    "Public error detail values must be strings, integers, finite floats, "
                    "booleans, or None."
                )
        return validated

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
