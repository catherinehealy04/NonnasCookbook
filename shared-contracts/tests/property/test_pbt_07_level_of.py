"""PBT-07 — `level_of(f)` is monotonically non-decreasing on [0.0, 1.0] and
returns HIGH/MEDIUM/LOW per the documented thresholds (BR-CONF-02)."""
from __future__ import annotations

from hypothesis import given, strategies as st

from shared_contracts.value_objects import ConfidenceLevel, level_of

_ORDER = {ConfidenceLevel.LOW: 0, ConfidenceLevel.MEDIUM: 1, ConfidenceLevel.HIGH: 2}

_floats = st.floats(min_value=0.0, max_value=1.0, allow_nan=False, allow_infinity=False)


@given(_floats, _floats)
def test_level_of_is_monotone(a: float, b: float) -> None:
    if a <= b:
        assert _ORDER[level_of(a)] <= _ORDER[level_of(b)]


@given(_floats)
def test_level_of_thresholds(f: float) -> None:
    level = level_of(f)
    if f >= 0.85:
        assert level is ConfidenceLevel.HIGH
    elif f >= 0.60:
        assert level is ConfidenceLevel.MEDIUM
    else:
        assert level is ConfidenceLevel.LOW
