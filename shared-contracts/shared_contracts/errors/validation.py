"""ContractValidationError — wraps Pydantic ValidationError so failures land on
the shared `ErrorResponse` shape (DP-U0-PERF-01, LC-U0-03)."""
from __future__ import annotations

from typing import Any, TypedDict

from pydantic import BaseModel, ValidationError

from shared_contracts.errors.base import U0Error
from shared_contracts.errors.codes import ErrorCode


class ValidationErrorDetail(TypedDict):
    loc: tuple[str | int, ...]
    msg: str
    type: str


class ContractValidationError(U0Error):
    """Raised by `parse_json[T]` when Pydantic rejects a payload.

    `errors` is a list of structured per-field details so consumers can build
    `ErrorResponse.details` without re-parsing the original Pydantic exception.
    """

    code = ErrorCode.CONTRACT_VALIDATION

    def __init__(
        self,
        message: str,
        *,
        errors: list[ValidationErrorDetail],
        model_name: str,
    ) -> None:
        super().__init__(message)
        self.errors = errors
        self.model_name = model_name

    @classmethod
    def from_pydantic(
        cls, exc: ValidationError, *, cls_: type[BaseModel] | None = None
    ) -> "ContractValidationError":
        """Build a ContractValidationError from a Pydantic ValidationError.

        `cls_` is the target model class (preferred over `exc.title` because
        `title` is human-formatted and not always the class name).
        """
        details: list[ValidationErrorDetail] = [
            {
                "loc": tuple(e["loc"]),
                "msg": e["msg"],
                "type": e["type"],
            }
            for e in exc.errors()
        ]
        model_name = cls_.__name__ if cls_ is not None else exc.title
        message = f"{model_name}: {len(details)} validation error(s)"
        return cls(message, errors=details, model_name=model_name)

    def _extra_log_fields(self) -> dict[str, Any]:
        return {
            "model_name": self.model_name,
            "error_count": len(self.errors),
        }
