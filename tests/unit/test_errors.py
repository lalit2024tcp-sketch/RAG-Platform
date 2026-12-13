from math import inf, nan
from typing import cast

import pytest

from rag_platform.core.errors import ApplicationError, ErrorCategory, SafeDetailValue


def test_application_error_defaults() -> None:
    error = ApplicationError()

    assert error.category is ErrorCategory.INTERNAL
    assert error.code == "application_error"
    assert error.message == "An application error occurred."
    assert str(error) == error.message
    assert error.details is None
    assert error.diagnostic_details is None


def test_application_error_accepts_custom_code_message_and_category() -> None:
    error = ApplicationError(
        "The supplied value is invalid.",
        category=ErrorCategory.VALIDATION,
        code="invalid_value",
    )

    assert error.category is ErrorCategory.VALIDATION
    assert error.code == "invalid_value"
    assert error.message == "The supplied value is invalid."


@pytest.mark.parametrize(
    "category",
    [
        ErrorCategory.VALIDATION,
        ErrorCategory.AUTHENTICATION_AUTHORIZATION,
        ErrorCategory.UNSUPPORTED_CAPABILITY,
        ErrorCategory.PROVIDER,
        ErrorCategory.STORAGE_PERSISTENCE,
        ErrorCategory.INTERNAL,
    ],
)
def test_all_contract_categories_are_supported(category: ErrorCategory) -> None:
    error = ApplicationError("A safe message.", category=category)

    assert error.category is category
    assert error.to_dict()["category"] == category.value


def test_public_details_are_optional_and_copied() -> None:
    supplied_details: dict[str, str | int] = {"field": "api_port", "limit": 65535}
    error = ApplicationError("Invalid port.", details=supplied_details)
    supplied_details["field"] = "changed"

    assert error.details == {"field": "api_port", "limit": 65535}
    assert error.to_dict()["details"] == {"field": "api_port", "limit": 65535}


def test_public_details_accept_supported_scalar_values() -> None:
    details: dict[str, SafeDetailValue] = {
        "text": "safe",
        "integer": 3,
        "float": 1.25,
        "boolean": True,
        "empty": None,
    }

    error = ApplicationError("Safe details.", details=details)

    assert error.to_dict()["details"] == details


@pytest.mark.parametrize("value", [{"nested": "value"}, ["value"], object()])
def test_public_details_reject_unsupported_values(value: object) -> None:
    typed_value = cast(SafeDetailValue, value)

    with pytest.raises(TypeError, match="Public error detail values"):
        ApplicationError(details={"value": typed_value})


@pytest.mark.parametrize("value", [nan, inf, -inf])
def test_public_details_reject_non_finite_floats(value: float) -> None:
    with pytest.raises(ValueError, match="floats must be finite"):
        ApplicationError(details={"value": value})


def test_internal_diagnostic_details_are_separate_from_public_details() -> None:
    error = ApplicationError(
        "The provider request failed.",
        code="provider_failure",
        category=ErrorCategory.PROVIDER,
        details={"provider": "example"},
        diagnostic_details={"response": "private provider response"},
    )

    assert error.diagnostic_details == {"response": "private provider response"}
    assert error.to_dict() == {
        "category": "provider",
        "code": "provider_failure",
        "message": "The provider request failed.",
        "details": {"provider": "example"},
    }


def test_to_dict_omits_details_when_not_explicitly_provided() -> None:
    error = ApplicationError()

    assert error.to_dict() == {
        "category": "internal",
        "code": "application_error",
        "message": "An application error occurred.",
    }


def test_diagnostic_details_and_exception_cause_are_not_serialized() -> None:
    cause = RuntimeError("private token: secret-value")
    error = ApplicationError(
        "The operation could not be completed.",
        diagnostic_details={
            "api_key": "secret-value",
            "prompt": "private prompt text",
            "provider_response": "private provider response",
            "stack_trace": "private traceback",
        },
    )
    error.__cause__ = cause

    payload = error.to_dict()

    assert set(payload) == {"category", "code", "message"}
    assert "secret-value" not in repr(payload)
    assert "private prompt text" not in repr(payload)
    assert "private provider response" not in repr(payload)
    assert "private traceback" not in repr(payload)
    assert str(cause) not in repr(payload)


def test_exception_chaining_preserves_the_original_cause() -> None:
    cause = ValueError("private lower-level detail")

    with pytest.raises(ApplicationError) as error_info:
        try:
            raise cause
        except ValueError as exc:
            raise ApplicationError("The operation could not be completed.") from exc

    assert error_info.value.__cause__ is cause
    assert "private lower-level detail" not in repr(error_info.value.to_dict())


@pytest.mark.parametrize(
    ("message", "code", "expected"),
    [
        ("", "valid_code", "User-facing error message must not be blank."),
        ("A safe message.", "  ", "Error code must not be blank."),
    ],
)
def test_blank_message_or_code_is_rejected(message: str, code: str, expected: str) -> None:
    with pytest.raises(ValueError, match=expected):
        ApplicationError(message, code=code)


@pytest.mark.parametrize("code", ["Uppercase", "with space", "bad-code", "line\nbreak", "a" * 65])
def test_malformed_error_codes_are_rejected(code: str) -> None:
    with pytest.raises(ValueError, match="lowercase snake_case"):
        ApplicationError(code=code)


@pytest.mark.parametrize("message", [None, 12])
def test_non_string_messages_raise_type_error(message: object) -> None:
    with pytest.raises(TypeError, match="message must be a string"):
        ApplicationError(message=cast(str, message))


@pytest.mark.parametrize("code", [None, 12])
def test_non_string_codes_raise_type_error(code: object) -> None:
    with pytest.raises(TypeError, match="Error code must be a string"):
        ApplicationError(code=cast(str, code))


def test_non_enum_category_is_rejected() -> None:
    with pytest.raises(TypeError, match="category must be an ErrorCategory value"):
        ApplicationError(category="internal")  # type: ignore[arg-type]
