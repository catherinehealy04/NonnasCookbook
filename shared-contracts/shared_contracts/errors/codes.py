"""ErrorCode StrEnum (DP-U0-ERR-02, LC-U0-04, BR-ERR-02).

Single source of truth for the closed set of error codes carried in
`ErrorResponse.code`. Adding a code is a U0 release.

`ERROR_CODE_STATUS_MAP` couples each code to its HTTP status so U1 exception
handlers can look up the response status from the code (BR-ERR-02). Codes that
never reach the wire as a top-level `ErrorResponse.code` (e.g. internal-only
discriminants) still map to a status for symmetry; consumers that only use the
public-facing subset can ignore the internal-only entries.
"""
from __future__ import annotations

from enum import StrEnum
from types import MappingProxyType
from typing import Mapping


class ErrorCode(StrEnum):
    # Public-API surface (domain-entities.md §2)
    VALIDATION_ERROR = "VALIDATION_ERROR"
    SCHEMA_VERSION_MISMATCH = "SCHEMA_VERSION_MISMATCH"
    IDEMPOTENCY_CONFLICT = "IDEMPOTENCY_CONFLICT"
    NOT_FOUND = "NOT_FOUND"
    UNAUTHORIZED = "UNAUTHORIZED"
    FORBIDDEN = "FORBIDDEN"
    INTERNAL_ERROR = "INTERNAL_ERROR"
    UPSTREAM_TIMEOUT = "UPSTREAM_TIMEOUT"

    # U0 typed-exception surface (LC-U0-03)
    SCHEMA_ENVELOPE_MISSING = "SCHEMA_ENVELOPE_MISSING"
    SCHEMA_COMPATIBILITY = "SCHEMA_COMPATIBILITY"
    UNKNOWN_LABEL = "UNKNOWN_LABEL"
    DEPRECATED_LABEL_EMITTED = "DEPRECATED_LABEL_EMITTED"
    UNKNOWN_REGISTRY_VERSION = "UNKNOWN_REGISTRY_VERSION"
    CONTRACT_VALIDATION = "CONTRACT_VALIDATION"


ERROR_CODE_STATUS_MAP: Mapping[ErrorCode, int] = MappingProxyType(
    {
        ErrorCode.VALIDATION_ERROR: 422,
        ErrorCode.SCHEMA_VERSION_MISMATCH: 409,
        ErrorCode.IDEMPOTENCY_CONFLICT: 409,
        ErrorCode.NOT_FOUND: 404,
        ErrorCode.UNAUTHORIZED: 401,
        ErrorCode.FORBIDDEN: 403,
        ErrorCode.INTERNAL_ERROR: 500,
        ErrorCode.UPSTREAM_TIMEOUT: 504,
        # Internal-discriminant codes still mapped for symmetry; U1 may surface
        # these under the public set above when translating typed exceptions.
        ErrorCode.SCHEMA_ENVELOPE_MISSING: 409,
        ErrorCode.SCHEMA_COMPATIBILITY: 409,
        ErrorCode.UNKNOWN_LABEL: 422,
        ErrorCode.DEPRECATED_LABEL_EMITTED: 422,
        ErrorCode.UNKNOWN_REGISTRY_VERSION: 409,
        ErrorCode.CONTRACT_VALIDATION: 422,
    }
)
