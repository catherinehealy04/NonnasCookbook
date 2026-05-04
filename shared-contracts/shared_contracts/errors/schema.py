"""Schema-envelope and version exceptions (BR-BASE-01, -03, -06; LC-U0-03)."""
from __future__ import annotations

from typing import Any, Literal

from shared_contracts.errors.base import SchemaError
from shared_contracts.errors.codes import ErrorCode


class SchemaVersionMismatchError(SchemaError):
    """Raised when an inbound payload's `schema_version` major does not match
    the consumer's expected major (BR-BASE-03)."""

    code = ErrorCode.SCHEMA_VERSION_MISMATCH

    def __init__(
        self,
        message: str,
        *,
        expected_major: int,
        received_major: int,
        model_name: str,
    ) -> None:
        super().__init__(message)
        self.expected_major = expected_major
        self.received_major = received_major
        self.model_name = model_name

    def _extra_log_fields(self) -> dict[str, Any]:
        return {
            "expected_major": self.expected_major,
            "received_major": self.received_major,
            "model_name": self.model_name,
        }


class SchemaEnvelopeMissingError(SchemaError):
    """Raised when an inbound payload omits the `schema_version` envelope
    field altogether (BR-BASE-01)."""

    code = ErrorCode.SCHEMA_ENVELOPE_MISSING

    def __init__(self, message: str, *, model_name: str) -> None:
        super().__init__(message)
        self.model_name = model_name

    def _extra_log_fields(self) -> dict[str, Any]:
        return {"model_name": self.model_name}


class SchemaCompatibilityError(SchemaError):
    """Raised when a minor/patch bump introduces a non-backward-compatible
    change (BR-BASE-06). Distinct from major-mismatch (use
    `SchemaVersionMismatchError` for that)."""

    code = ErrorCode.SCHEMA_COMPATIBILITY

    def __init__(
        self,
        message: str,
        *,
        expected: str,
        received: str,
        kind: Literal["minor", "patch"],
    ) -> None:
        super().__init__(message)
        self.expected = expected
        self.received = received
        self.kind = kind

    def _extra_log_fields(self) -> dict[str, Any]:
        return {
            "expected": self.expected,
            "received": self.received,
            "kind": self.kind,
        }
