"""Label-registry exceptions (BR-REG-03, BR-REG-04; LC-U0-03)."""
from __future__ import annotations

from typing import Any

from shared_contracts.errors.base import RegistryError
from shared_contracts.errors.codes import ErrorCode


class UnknownLabelError(RegistryError):
    """Raised when a `LabelEntry` references a value not in the active
    registry snapshot for `(dimension, version)` (BR-REG-04)."""

    code = ErrorCode.UNKNOWN_LABEL

    def __init__(
        self,
        message: str,
        *,
        dimension: str,
        value: str,
        version: str,
    ) -> None:
        super().__init__(message)
        self.dimension = dimension
        self.value = value
        self.version = version

    def _extra_log_fields(self) -> dict[str, Any]:
        return {
            "dimension": self.dimension,
            "value": self.value,
            "version": self.version,
        }


class DeprecatedLabelEmittedError(RegistryError):
    """Raised at the producer side when code emits a label that the active
    registry has marked deprecated (BR-REG-03)."""

    code = ErrorCode.DEPRECATED_LABEL_EMITTED

    def __init__(
        self,
        message: str,
        *,
        dimension: str,
        value: str,
        replacement: str | None,
    ) -> None:
        super().__init__(message)
        self.dimension = dimension
        self.value = value
        self.replacement = replacement

    def _extra_log_fields(self) -> dict[str, Any]:
        return {
            "dimension": self.dimension,
            "value": self.value,
            "replacement": self.replacement,
        }


class UnknownRegistryVersionError(RegistryError):
    """Raised when a payload references a registry `(dimension, version)`
    pair the consumer has no snapshot for (BR-REG-04)."""

    code = ErrorCode.UNKNOWN_REGISTRY_VERSION

    def __init__(self, message: str, *, dimension: str, version: str) -> None:
        super().__init__(message)
        self.dimension = dimension
        self.version = version

    def _extra_log_fields(self) -> dict[str, Any]:
        return {"dimension": self.dimension, "version": self.version}
