"""PBT-11 — every concrete CrossProcessModel subclass uses Strict markers on
int/float/bool fields (including list[T]/T|None nesting); UUID, datetime,
Enum, Literal MUST NOT carry Strict.
"""
from __future__ import annotations

import datetime as _dt
import enum
import inspect
import typing
import uuid
from typing import Any, Literal, get_args, get_origin

import pydantic_core
from pydantic import BaseModel
from pydantic.fields import FieldInfo

import shared_contracts  # noqa: F401  ensure subclasses are registered

from shared_contracts._internal.base_models import CrossProcessModel

_STRICT_REQUIRED = (int, float, bool)
_STRICT_FORBIDDEN = (uuid.UUID, _dt.datetime, _dt.date, _dt.time, enum.Enum)


def _all_concrete_subclasses(cls: type) -> list[type]:
    out: list[type] = []
    for sub in cls.__subclasses__():
        out.append(sub)
        out.extend(_all_concrete_subclasses(sub))
    return out


def _unwrap_optional(tp: Any) -> Any:
    if get_origin(tp) is typing.Union:
        non_none = [a for a in get_args(tp) if a is not type(None)]
        if len(non_none) == 1:
            return non_none[0]
    return tp


def _unwrap_collection(tp: Any) -> Any:
    origin = get_origin(tp)
    if origin in (list, tuple, set, frozenset):
        args = get_args(tp)
        if args:
            return args[0]
    return tp


def _innermost_type(tp: Any) -> Any:
    seen = set()
    while id(tp) not in seen:
        seen.add(id(tp))
        tp = _unwrap_optional(tp)
        tp = _unwrap_collection(tp)
    return tp


def _has_strict_marker(field: FieldInfo) -> bool:
    """True if the FieldInfo carries a pydantic Strict marker."""
    for meta in field.metadata or []:
        if isinstance(meta, pydantic_core.core_schema.SerSchema):  # pragma: no cover
            continue
        if meta.__class__.__name__ == "Strict":
            return True
    return False


def _is_literal(tp: Any) -> bool:
    return get_origin(tp) is Literal


def test_strict_markers_on_cross_process_models() -> None:
    subs = _all_concrete_subclasses(CrossProcessModel)
    assert subs, "expected at least one concrete CrossProcessModel"

    for cls in subs:
        for name, field in cls.model_fields.items():
            tp = _innermost_type(field.annotation)
            origin = inspect.isclass(tp) and tp

            if origin in _STRICT_REQUIRED:
                assert _has_strict_marker(field), (
                    f"{cls.__name__}.{name}: numeric/bool field missing Strict marker"
                )
            elif origin and isinstance(origin, type) and issubclass(origin, _STRICT_FORBIDDEN):
                assert not _has_strict_marker(field), (
                    f"{cls.__name__}.{name}: UUID/datetime/Enum/date/time MUST NOT be Strict"
                )
            elif _is_literal(tp):
                assert not _has_strict_marker(field), (
                    f"{cls.__name__}.{name}: Literal MUST NOT be Strict"
                )
            # Else: nested BaseModel / str / dict — no rule.
