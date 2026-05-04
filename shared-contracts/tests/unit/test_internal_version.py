"""Tests for SemVer parsing, major/minor compat, and VersionEnvelope (Step 2)."""
from __future__ import annotations

import pytest
from pydantic import ValidationError

from shared_contracts._internal.version import (
    VersionEnvelope,
    is_major_match,
    is_minor_compatible,
    parse_version,
)


class TestParseVersion:
    @pytest.mark.parametrize(
        "value,expected",
        [
            ("0.0.0", (0, 0, 0)),
            ("1.2.3", (1, 2, 3)),
            ("10.20.30", (10, 20, 30)),
        ],
    )
    def test_accepts(self, value: str, expected: tuple[int, int, int]) -> None:
        v = parse_version(value)
        assert (v.major, v.minor, v.patch) == expected

    @pytest.mark.parametrize("value", ["1.2", "1.2.3.4", "1.2.x", "", "v1.2.3"])
    def test_rejects(self, value: str) -> None:
        with pytest.raises(ValueError):
            parse_version(value)


class TestIsMajorMatch:
    @pytest.mark.parametrize(
        "declared,received,expected",
        [
            ("1.2.3", "1.4.0", True),
            ("1.0.0", "1.99.99", True),
            ("1.2.3", "2.0.0", False),
            ("0.1.0", "0.1.1", True),  # 0.x: same major (0) → match per parse_version
        ],
    )
    def test_table(self, declared: str, received: str, expected: bool) -> None:
        assert is_major_match(declared, received) is expected


class TestIsMinorCompatible:
    """Per BR-BASE-06, with extra=forbid, minor compat means same major only."""

    @pytest.mark.parametrize(
        "declared,received,expected",
        [
            ("1.2.3", "1.4.0", True),   # forward minor
            ("1.4.0", "1.2.3", True),   # backward minor (consumer older than producer's lower bound)
            ("1.2.3", "2.0.0", False),  # cross-major
            ("2.0.0", "1.9.9", False),  # cross-major reverse
        ],
    )
    def test_table(self, declared: str, received: str, expected: bool) -> None:
        assert is_minor_compatible(declared, received) is expected


class TestVersionEnvelope:
    def test_accepts_valid_semver(self) -> None:
        env = VersionEnvelope(schema_version="1.2.3")
        assert env.schema_version == "1.2.3"

    @pytest.mark.parametrize("bad", ["1.2", "v1.2.3", "abc", "1.2.3.4"])
    def test_rejects_malformed(self, bad: str) -> None:
        with pytest.raises(ValidationError):
            VersionEnvelope(schema_version=bad)

    def test_rejects_missing_field(self) -> None:
        with pytest.raises(ValidationError):
            VersionEnvelope()  # type: ignore[call-arg]

    def test_rejects_extra_fields(self) -> None:
        with pytest.raises(ValidationError):
            VersionEnvelope(schema_version="1.0.0", surprise="x")  # type: ignore[call-arg]
