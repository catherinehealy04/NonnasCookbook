"""PBT-01 — every concrete CrossProcessModel subclass declares extra='forbid'.

Walks `CrossProcessModel.__subclasses__()` reflectively. Inherited config from
the boundary base class is the source of truth (BR-BASE-01); a subclass that
overrides `model_config` to relax `extra` would fail this property.
"""
from __future__ import annotations

import shared_contracts  # noqa: F401  ensure subclasses are registered

from shared_contracts._internal.base_models import CrossProcessModel


def _all_concrete_subclasses(cls: type) -> list[type]:
    out: list[type] = []
    for sub in cls.__subclasses__():
        out.append(sub)
        out.extend(_all_concrete_subclasses(sub))
    return out


def test_every_cross_process_model_forbids_extras() -> None:
    subs = _all_concrete_subclasses(CrossProcessModel)
    assert subs, "expected at least one concrete CrossProcessModel"
    for sub in subs:
        cfg = sub.model_config
        assert cfg.get("extra") == "forbid", (
            f"{sub.__name__} must inherit extra='forbid' (got {cfg.get('extra')!r})"
        )
