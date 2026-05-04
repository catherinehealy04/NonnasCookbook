"""Boundary-tagged base classes (DP-U0-CFG-01).

CrossProcessModel — Python-to-Python payloads (CP-Queue, CP-Callback). snake_case.
PublicAPIModel    — REST DTOs (CP-Public). camelCase aliases on the wire.
CorrelatableMixin — adds .correlation_fields() to models carrying correlation_id.

Every concrete subclass MUST set _BOUNDARY: ClassVar[BoundaryKind] so PBT-12 can
introspect and assert serialisation-rule compliance.
"""
from __future__ import annotations

from typing import Any, ClassVar

from pydantic import BaseModel, ConfigDict

from shared_contracts._internal.boundary import BoundaryKind


def _to_camel(snake: str) -> str:
    head, *tail = snake.split("_")
    return head + "".join(part.title() for part in tail)


class CrossProcessModel(BaseModel):
    """Base for CP-Queue and CP-Callback payloads."""

    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        populate_by_name=False,
    )
    _BOUNDARY: ClassVar[BoundaryKind]


class PublicAPIModel(BaseModel):
    """Base for CP-Public REST DTOs (camelCase on wire, snake_case in Python)."""

    model_config = ConfigDict(
        extra="forbid",
        populate_by_name=True,
        alias_generator=_to_camel,
    )
    _BOUNDARY: ClassVar[BoundaryKind] = BoundaryKind.CP_PUBLIC


class CorrelatableMixin:
    """Mixin for cross-process models that carry correlation_id (BR-JOB-03)."""

    def correlation_fields(self) -> dict[str, Any]:
        # Implementation lives in shared_contracts.logging to avoid cycle;
        # the mixin form delegates there.
        from shared_contracts.logging import correlation_fields

        return correlation_fields(self)
