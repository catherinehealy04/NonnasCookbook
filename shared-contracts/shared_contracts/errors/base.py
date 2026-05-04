"""Typed exception base classes (DP-U0-ERR-01, LC-U0-03).

Hierarchy is exactly two levels deep under `U0Error`. Concrete exceptions live
in sibling modules (schema.py, registry.py, validation.py).

`U0Error` deliberately does NOT inherit from `pydantic.ValidationError` (cross-
unit obligation X-NFRD-02). U1's `RequestValidationError` handler must translate
Pydantic's native ValidationError into `ErrorResponse` independently.
"""
from __future__ import annotations

from typing import Any

from shared_contracts.errors.codes import ErrorCode


class U0Error(Exception):
    """Root of the U0 typed-exception hierarchy.

    Carries the wire-level `code: ErrorCode`. `to_log_fields()` delegates to
    `shared_contracts.logging.error_context` (DP-U0-OBS-02) so call sites can
    splat structured-log keys directly into a logger `extra=` argument.
    """

    code: ErrorCode

    def __init__(self, message: str, *, code: ErrorCode | None = None) -> None:
        super().__init__(message)
        if code is not None:
            self.code = code

    def to_log_fields(self) -> dict[str, Any]:
        # Imported lazily to avoid a circular import: logging.py imports
        # U0Error to type-check `error_context(exc)`.
        from shared_contracts.logging import error_context

        return error_context(self)

    def _extra_log_fields(self) -> dict[str, Any]:
        """Override in concrete subclasses to reflect typed attributes."""
        return {}


class SchemaError(U0Error):
    """Intermediate category for schema-envelope and version errors (BR-BASE-*).

    Concrete subclasses set their own `code`. Catching `SchemaError` lets a
    consumer treat the whole category uniformly without enumerating subclasses.
    """


class RegistryError(U0Error):
    """Intermediate category for label-registry errors (BR-REG-*)."""
