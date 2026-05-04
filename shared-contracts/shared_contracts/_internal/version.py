"""Version envelope and SemVer comparison helpers.

Per BR-BASE-01..06 and NFR-U0-EVO-01..03:
- Major bumps are breaking; consumers MUST run matching majors.
- Minor bumps are reserved for constraint relaxation / documentation.
- Patch bumps are documentation-only.
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Annotated

from pydantic import BaseModel, ConfigDict, StringConstraints, field_validator

from shared_contracts._internal.patterns import SEMVER


@dataclass(frozen=True, slots=True)
class _Version:
    major: int
    minor: int
    patch: int


def parse_version(value: str) -> _Version:
    """Parse a SemVer string into (major, minor, patch). Raises ValueError on bad input."""
    if not SEMVER.matches(value):
        raise ValueError(f"not a valid SemVer string: {value!r}")
    parts = value.split(".")
    return _Version(int(parts[0]), int(parts[1]), int(parts[2]))


def is_major_match(declared: str, received: str) -> bool:
    """True iff the major versions match. Used by BR-BASE-03 drift detection."""
    return parse_version(declared).major == parse_version(received).major


def is_minor_compatible(declared: str, received: str) -> bool:
    """True iff `received` is acceptable to a consumer expecting `declared`.

    Per BR-BASE-06: minor bumps are constraint relaxation only — consumers
    accept the same major and any minor/patch. Cross-major is never compatible.
    extra=forbid means we cannot accept new fields under a minor bump even
    when the consumer is older; the consumer must be redeployed.
    """
    d = parse_version(declared)
    r = parse_version(received)
    return d.major == r.major


SchemaVersionStr = Annotated[
    str,
    StringConstraints(min_length=5, max_length=32, pattern=r"^\d+\.\d+\.\d+$"),
]


class VersionEnvelope(BaseModel):
    """Marker mixin contract: every cross-process model carries `schema_version`.

    Concrete cross-process models embed this field directly via Annotated typing
    rather than inheriting; this class exists primarily for documentation and
    for the validator below to be reusable.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    schema_version: SchemaVersionStr

    @field_validator("schema_version")
    @classmethod
    def _check_semver(cls, value: str) -> str:
        if not SEMVER.matches(value):
            raise ValueError(f"schema_version must be SemVer; got {value!r}")
        return value
