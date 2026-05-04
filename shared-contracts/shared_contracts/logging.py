"""correlation_fields, error_context — structured-log helpers (DP-U0-OBS-01..02).

Two parallel free functions:
  * `correlation_fields(model)` — identity context from a cross-process model.
  * `error_context(exc)` — error context from a U0 typed exception.

Method bindings on `CorrelatableMixin.correlation_fields()` and
`U0Error.to_log_fields()` delegate here so call sites can pick the form that
reads cleanest. The two compose cleanly:

    extra={**job.correlation_fields(), **exc.to_log_fields()}
"""
from __future__ import annotations

from typing import Any

from pydantic import BaseModel

from shared_contracts.errors.base import U0Error


def correlation_fields(model: BaseModel) -> dict[str, Any]:
    """Return identity context for a cross-process model. NFR-U0-OBS-02.

    Raises TypeError if the model has no `correlation_id` (i.e. it is not a
    cross-process model in the BR-JOB-03 sense).
    """
    if not hasattr(model, "correlation_id"):
        raise TypeError(
            f"{type(model).__name__} is not a cross-process model "
            "(no correlation_id field)"
        )
    envelope = getattr(model, "schema_version", None)
    return {
        "correlation_id": str(getattr(model, "correlation_id")),
        "job_id": str(getattr(model, "job_id", "")),
        "model_name": type(model).__name__,
        "schema_version": str(envelope) if envelope else "",
    }


def error_context(exc: U0Error) -> dict[str, Any]:
    """Return error context for a U0 typed exception. NFR-U0-OBS-01.

    Merges the base `error_code` + `error_type` keys with whatever the
    subclass returns from `_extra_log_fields()`.
    """
    base = {
        "error_code": exc.code.value,
        "error_type": type(exc).__name__,
    }
    return {**base, **exc._extra_log_fields()}
