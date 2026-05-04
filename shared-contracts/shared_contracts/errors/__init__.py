"""Public re-exports for the errors package.

Order matches LC-U0-03 / LC-U0-04: codes + response first (data shapes), then
the exception hierarchy (root → categories → concrete).
"""
from shared_contracts.errors.base import RegistryError, SchemaError, U0Error
from shared_contracts.errors.codes import ERROR_CODE_STATUS_MAP, ErrorCode
from shared_contracts.errors.registry import (
    DeprecatedLabelEmittedError,
    UnknownLabelError,
    UnknownRegistryVersionError,
)
from shared_contracts.errors.response import ErrorResponse
from shared_contracts.errors.schema import (
    SchemaCompatibilityError,
    SchemaEnvelopeMissingError,
    SchemaVersionMismatchError,
)
from shared_contracts.errors.validation import (
    ContractValidationError,
    ValidationErrorDetail,
)

__all__ = [
    "ERROR_CODE_STATUS_MAP",
    "ContractValidationError",
    "DeprecatedLabelEmittedError",
    "ErrorCode",
    "ErrorResponse",
    "RegistryError",
    "SchemaCompatibilityError",
    "SchemaEnvelopeMissingError",
    "SchemaError",
    "SchemaVersionMismatchError",
    "U0Error",
    "UnknownLabelError",
    "UnknownRegistryVersionError",
    "ValidationErrorDetail",
]
