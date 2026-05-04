"""parse_json[T] — fast-path JSON parser (DP-U0-PERF-01, X-NFRD-03, PBT-13).

Consumers parse cross-process JSON exclusively through this helper:
  * `model_validate_json` is Pydantic v2's C-extension fast path (NFR-U0-PERF-01).
  * `pydantic.ValidationError` is wrapped into `ContractValidationError` so
    failures land on the shared `ErrorResponse` shape (NFR-U0-REL-01..03).
"""
from __future__ import annotations

from typing import TypeVar

from pydantic import BaseModel, ValidationError

from shared_contracts.errors.validation import ContractValidationError

T = TypeVar("T", bound=BaseModel)


def parse_json(raw: bytes | str, cls: type[T]) -> T:
    """Single fast path from JSON bytes/str to a U0 model.

    PBT-13 (correctness only) round-trips every cross-process model through
    this helper; the wall-clock budget is enforced separately by
    `tests/perf/test_validation_latency.py`.
    """
    try:
        return cls.model_validate_json(raw)
    except ValidationError as exc:
        raise ContractValidationError.from_pydantic(exc, cls_=cls) from exc
