"""Unit tests for ConfidenceCalibrator — PBT-U2-02 and formula correctness."""
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from extraction_worker.pipeline.calibrator import calibrate


def _run(ocr: float, fields: dict, cat: float, threshold: float = 0.85) -> tuple:
    return calibrate(
        ocr_overall_confidence=ocr,
        field_confidences=fields,
        category_overall_confidence=cat,
        auto_accept_threshold=threshold,
        calibrator_version="test",
    )


class TestCalibratorFormula:
    def test_known_values(self):
        fields = {"title": 0.9, "ingredients": 0.8, "instructions": 0.7}
        internal, sc = _run(0.8, fields, 0.9)
        llm_score = (0.9 + 0.8 + 0.7) / 3
        expected = 0.8 * 0.3 + llm_score * 0.5 + 0.9 * 0.2
        assert abs(internal.overall_score - expected) < 1e-9

    def test_auto_accept_true_above_threshold(self):
        fields = {"title": 1.0, "ingredients": 1.0, "instructions": 1.0}
        internal, _ = _run(1.0, fields, 1.0, threshold=0.85)
        assert internal.auto_accept is True

    def test_auto_accept_false_below_threshold(self):
        fields = {"title": 0.1, "ingredients": 0.1, "instructions": 0.1}
        internal, _ = _run(0.1, fields, 0.1, threshold=0.85)
        assert internal.auto_accept is False

    def test_field_flags_below_threshold(self):
        fields = {"title": 0.9, "ingredients": 0.5, "instructions": 0.3}
        internal, _ = _run(0.8, fields, 0.7)
        assert "ingredients" in internal.field_flags
        assert "instructions" in internal.field_flags
        assert "title" not in internal.field_flags

    def test_missing_required_field_defaults_to_0_5(self):
        fields = {"title": 0.9}  # ingredients and instructions missing
        internal, _ = _run(0.8, fields, 0.7)
        llm_score = (0.9 + 0.5 + 0.5) / 3  # defaults applied
        expected = 0.8 * 0.3 + llm_score * 0.5 + 0.7 * 0.2
        assert abs(internal.overall_score - expected) < 1e-9

    def test_sc_confidence_report_overall_in_bounds(self):
        fields = {"title": 0.7, "ingredients": 0.6, "instructions": 0.8}
        _, sc = _run(0.75, fields, 0.65)
        assert 0.0 <= sc.overall_confidence <= 1.0

    def test_sc_field_confidence_keys_match_input(self):
        fields = {"title": 0.9, "ingredients": 0.8, "instructions": 0.7}
        _, sc = _run(0.8, fields, 0.9)
        assert set(sc.field_confidence.keys()) == set(fields.keys())


# PBT-U2-02: overall_score always in [0.0, 1.0]
@given(
    ocr=st.floats(min_value=0.0, max_value=1.0),
    title=st.floats(min_value=0.0, max_value=1.0),
    ingr=st.floats(min_value=0.0, max_value=1.0),
    instr=st.floats(min_value=0.0, max_value=1.0),
    cat=st.floats(min_value=0.0, max_value=1.0),
)
@settings(max_examples=500)
def test_pbt_u2_02_overall_score_in_bounds(ocr, title, ingr, instr, cat):
    fields = {"title": title, "ingredients": ingr, "instructions": instr}
    internal, sc = calibrate(
        ocr_overall_confidence=ocr,
        field_confidences=fields,
        category_overall_confidence=cat,
        auto_accept_threshold=0.85,
        calibrator_version="pbt",
    )
    assert 0.0 <= internal.overall_score <= 1.0
    assert 0.0 <= sc.overall_confidence <= 1.0
