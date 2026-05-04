"""Centralised regex inventory. Every regex used anywhere in U0 lives here.

Each pattern is anchored, uses simple character classes, and has no nested
quantifiers. The BoundedPattern wrapper couples each pattern to a max_length
so a regex match never sees unbounded input.
"""
from __future__ import annotations

import re
from dataclasses import dataclass

from shared_contracts._internal.caps import (
    IDENTIFIER_MAX,
    URL_MAX,
)


@dataclass(frozen=True, slots=True)
class BoundedPattern:
    """A regex bound to a max_length cap. validate() rejects oversize input
    before invoking the regex engine, which is the actual ReDoS defense."""

    pattern: re.Pattern[str]
    max_length: int

    def __post_init__(self) -> None:
        if self.max_length <= 0:
            raise ValueError("BoundedPattern.max_length must be positive")

    def matches(self, value: str) -> bool:
        if len(value) > self.max_length:
            return False
        return self.pattern.match(value) is not None


# Anchored, no nested quantifiers. KEBAB_CASE allows single-char identifiers.
KEBAB_CASE = BoundedPattern(
    pattern=re.compile(r"^[a-z][a-z0-9-]*[a-z0-9]$|^[a-z]$"),
    max_length=IDENTIFIER_MAX,
)

SEMVER = BoundedPattern(
    pattern=re.compile(r"^\d+\.\d+\.\d+$"),
    max_length=32,
)

LABEL_VALUE = BoundedPattern(
    pattern=re.compile(r"^[a-z][a-z0-9-]*$"),
    max_length=IDENTIFIER_MAX,
)

URL_HTTPS = BoundedPattern(
    pattern=re.compile(r"^https://[A-Za-z0-9.-]+(/[A-Za-z0-9._~:/?#@!$&'()*+,;=%-]*)?$"),
    max_length=URL_MAX,
)
