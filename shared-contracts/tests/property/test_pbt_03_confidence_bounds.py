"""PBT-03 — for every Hypothesis-generated ConfidenceReport, every
confidence value sits in [0.0, 1.0]."""
from __future__ import annotations

from hypothesis import given

from shared_contracts.testing.strategies import confidence_report_strategy
from shared_contracts.value_objects import ConfidenceReport


@given(confidence_report_strategy())
def test_confidence_values_are_bounded(r: ConfidenceReport) -> None:
    assert 0.0 <= r.overall_confidence <= 1.0
    for value in r.field_confidence.values():
        assert 0.0 <= value <= 1.0
