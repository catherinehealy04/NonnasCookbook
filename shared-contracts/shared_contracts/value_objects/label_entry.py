"""LabelEntry — a label drawn from a registry, carrying provenance.

BR-VO-02 invariants enforced here:
  1. `dimension` matches `^[a-z][a-z0-9_]*$`.
  2. `value` matches `^[a-z][a-z0-9-]*$` (LABEL_VALUE).
  3. `(dimension, value)` MUST exist in the active LabelRegistry — runtime
     check, lives in `shared_contracts.registry` (BR-REG-04), NOT enforced
     here so this module stays import-cycle-free.
  4. `registry_version` is SemVer.

Boundary: plain BaseModel (IP-Internal). The host model controls serialisation.
"""
from __future__ import annotations

import re

from pydantic import BaseModel, ConfigDict, field_validator

from shared_contracts._internal.patterns import LABEL_VALUE, SEMVER

_DIMENSION_RE = re.compile(r"^[a-z][a-z0-9_]*$")


class LabelEntry(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    dimension: str
    value: str
    registry_version: str

    @field_validator("dimension")
    @classmethod
    def _check_dimension(cls, v: str) -> str:
        if not _DIMENSION_RE.match(v) or len(v) > 64:
            raise ValueError(f"invalid dimension: {v!r}")
        return v

    @field_validator("value")
    @classmethod
    def _check_value(cls, v: str) -> str:
        if not LABEL_VALUE.matches(v):
            raise ValueError(f"invalid label value: {v!r}")
        return v

    @field_validator("registry_version")
    @classmethod
    def _check_version(cls, v: str) -> str:
        if not SEMVER.matches(v):
            raise ValueError(f"registry_version must be SemVer: {v!r}")
        return v
