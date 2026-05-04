"""Direct tests for BoundedPattern + every named pattern (Step 2 / NFR-U0-SEC-02)."""
from __future__ import annotations

import re

import pytest

from shared_contracts._internal.patterns import (
    KEBAB_CASE,
    LABEL_VALUE,
    SEMVER,
    URL_HTTPS,
    BoundedPattern,
)


class TestBoundedPattern:
    def test_rejects_oversize_input_before_pattern_check(self) -> None:
        # Pattern that would match anything; cap rejects regardless.
        bp = BoundedPattern(re.compile(r"^.*$"), max_length=4)
        assert bp.matches("abcd") is True
        assert bp.matches("abcde") is False

    def test_rejects_unanchored_mismatch(self) -> None:
        bp = BoundedPattern(re.compile(r"^foo$"), max_length=10)
        assert bp.matches("foo") is True
        assert bp.matches("foobar") is False
        assert bp.matches("xfoo") is False

    def test_rejects_zero_or_negative_max_length(self) -> None:
        with pytest.raises(ValueError):
            BoundedPattern(re.compile(r"^x$"), max_length=0)
        with pytest.raises(ValueError):
            BoundedPattern(re.compile(r"^x$"), max_length=-1)


class TestKebabCase:
    @pytest.mark.parametrize(
        "value",
        ["a", "ab", "abc", "meal-type", "kebab-case-thing", "x9", "a-1-b"],
    )
    def test_accepts(self, value: str) -> None:
        assert KEBAB_CASE.matches(value)

    @pytest.mark.parametrize(
        "value",
        ["", "-foo", "foo-", "Foo", "foo_bar", "1foo", "foo--bar".replace("--", "—"), "a" * 65],
    )
    def test_rejects(self, value: str) -> None:
        assert not KEBAB_CASE.matches(value)


class TestSemver:
    @pytest.mark.parametrize("value", ["0.0.0", "1.2.3", "10.20.30", "0.1.0"])
    def test_accepts(self, value: str) -> None:
        assert SEMVER.matches(value)

    @pytest.mark.parametrize(
        "value",
        ["1.2", "1.2.3.4", "1.2.x", "v1.2.3", "1.2.3-alpha", ""],
    )
    def test_rejects(self, value: str) -> None:
        assert not SEMVER.matches(value)


class TestLabelValue:
    @pytest.mark.parametrize("value", ["breakfast", "vegan", "gluten-free", "x"])
    def test_accepts(self, value: str) -> None:
        assert LABEL_VALUE.matches(value)

    @pytest.mark.parametrize("value", ["", "Breakfast", "1breakfast", "-x", "x_y"])
    def test_rejects(self, value: str) -> None:
        assert not LABEL_VALUE.matches(value)


class TestUrlHttps:
    @pytest.mark.parametrize(
        "value",
        ["https://example.com", "https://example.com/path", "https://x.y/a?b=c#d"],
    )
    def test_accepts(self, value: str) -> None:
        assert URL_HTTPS.matches(value)

    @pytest.mark.parametrize(
        "value",
        ["http://example.com", "ftp://example.com", "example.com", "https://"],
    )
    def test_rejects(self, value: str) -> None:
        assert not URL_HTTPS.matches(value)
