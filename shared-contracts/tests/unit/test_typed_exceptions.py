"""Per-exception unit tests (NFR-U0-OBS-01, LC-U0-03).

For each concrete exception, instantiate with the documented fields and verify:
  - `.code` is the right ErrorCode member,
  - `_extra_log_fields()` reflects the typed attributes,
  - `to_log_fields()` (delegating to `error_context`) merges the base
    `error_code`/`error_type` with `_extra_log_fields()`.
"""
from __future__ import annotations

from pydantic import BaseModel, ValidationError

from shared_contracts.errors import (
    ContractValidationError,
    DeprecatedLabelEmittedError,
    ErrorCode,
    SchemaCompatibilityError,
    SchemaEnvelopeMissingError,
    SchemaVersionMismatchError,
    U0Error,
    UnknownLabelError,
    UnknownRegistryVersionError,
)


def _check_log_fields(exc: U0Error, expected_extra: dict[str, object]) -> None:
    """Common shape check on to_log_fields(): error_code + error_type + extras."""
    fields = exc.to_log_fields()
    assert fields["error_code"] == exc.code.value
    assert fields["error_type"] == type(exc).__name__
    for key, value in expected_extra.items():
        assert fields[key] == value


def test_schema_version_mismatch_error() -> None:
    exc = SchemaVersionMismatchError(
        "major mismatch",
        expected_major=1,
        received_major=2,
        model_name="ExtractionJob",
    )
    assert exc.code is ErrorCode.SCHEMA_VERSION_MISMATCH
    extra = exc._extra_log_fields()
    assert extra == {
        "expected_major": 1,
        "received_major": 2,
        "model_name": "ExtractionJob",
    }
    _check_log_fields(exc, extra)


def test_schema_envelope_missing_error() -> None:
    exc = SchemaEnvelopeMissingError("missing", model_name="MealPlanResult")
    assert exc.code is ErrorCode.SCHEMA_ENVELOPE_MISSING
    assert exc._extra_log_fields() == {"model_name": "MealPlanResult"}
    _check_log_fields(exc, {"model_name": "MealPlanResult"})


def test_schema_compatibility_error() -> None:
    exc = SchemaCompatibilityError(
        "minor bump added required field",
        expected="1.2.0",
        received="1.3.0",
        kind="minor",
    )
    assert exc.code is ErrorCode.SCHEMA_COMPATIBILITY
    assert exc._extra_log_fields() == {
        "expected": "1.2.0",
        "received": "1.3.0",
        "kind": "minor",
    }


def test_unknown_label_error() -> None:
    exc = UnknownLabelError(
        "no such label",
        dimension="cuisine",
        value="lichen-cuisine",
        version="1.0.0",
    )
    assert exc.code is ErrorCode.UNKNOWN_LABEL
    assert exc._extra_log_fields() == {
        "dimension": "cuisine",
        "value": "lichen-cuisine",
        "version": "1.0.0",
    }


def test_deprecated_label_emitted_error() -> None:
    exc = DeprecatedLabelEmittedError(
        "deprecated emitted",
        dimension="diet",
        value="paleo",
        replacement="grain-free",
    )
    assert exc.code is ErrorCode.DEPRECATED_LABEL_EMITTED
    assert exc._extra_log_fields() == {
        "dimension": "diet",
        "value": "paleo",
        "replacement": "grain-free",
    }


def test_deprecated_label_emitted_error_no_replacement() -> None:
    exc = DeprecatedLabelEmittedError(
        "deprecated emitted",
        dimension="diet",
        value="paleo",
        replacement=None,
    )
    assert exc._extra_log_fields()["replacement"] is None


def test_unknown_registry_version_error() -> None:
    exc = UnknownRegistryVersionError(
        "unknown version", dimension="meal_type", version="9.9.9"
    )
    assert exc.code is ErrorCode.UNKNOWN_REGISTRY_VERSION
    assert exc._extra_log_fields() == {
        "dimension": "meal_type",
        "version": "9.9.9",
    }


def test_contract_validation_error_from_pydantic() -> None:
    class _Demo(BaseModel):
        x: int
        y: str

    raised: ValidationError | None = None
    try:
        _Demo.model_validate({"x": "not-an-int"})
    except ValidationError as exc:
        raised = exc
    assert raised is not None

    cve = ContractValidationError.from_pydantic(raised, cls_=_Demo)
    assert cve.code is ErrorCode.CONTRACT_VALIDATION
    assert cve.model_name == "_Demo"
    assert len(cve.errors) >= 1  # at least the int coercion error
    extra = cve._extra_log_fields()
    assert extra == {"model_name": "_Demo", "error_count": len(cve.errors)}


def test_u0error_is_not_pydantic_validationerror() -> None:
    """X-NFRD-02: U0 typed exceptions must not inherit from
    pydantic.ValidationError, so FastAPI's RequestValidationError handler does
    not intercept them ahead of U1's shared-ErrorResponse handler."""
    assert not issubclass(U0Error, ValidationError)
