"""ConfidenceCalibrator — pure function (BR-U2-CALIB-01..04).

Maps worker-internal component scores to shared_contracts.ConfidenceReport.
"""
from __future__ import annotations

import dataclasses

from shared_contracts.value_objects.confidence import (
    ConfidenceReport,
    ExtractionMethod,
)


@dataclasses.dataclass
class ComponentScores:
    ocr_score: float
    llm_score: float
    class_score: float


@dataclasses.dataclass
class InternalConfidenceReport:
    """Worker-internal calibration result, before mapping to shared_contracts shape."""

    overall_score: float
    auto_accept: bool
    component_scores: ComponentScores
    field_flags: dict[str, float]  # fields with confidence < 0.6


_OCR_WEIGHT = 0.3
_LLM_WEIGHT = 0.5
_CLASS_WEIGHT = 0.2
_FLAG_THRESHOLD = 0.6
_REQUIRED_FIELDS = ("title", "ingredients", "instructions")


def calibrate(
    ocr_overall_confidence: float,
    field_confidences: dict[str, float],
    category_overall_confidence: float,
    auto_accept_threshold: float,
    calibrator_version: str,
) -> tuple[InternalConfidenceReport, ConfidenceReport]:
    """Return both the internal report and the shared_contracts ConfidenceReport.

    BR-U2-CALIB-01: overall_score = ocr×0.3 + llm×0.5 + class×0.2
    BR-U2-CALIB-02: auto_accept = overall_score >= AUTO_ACCEPT_THRESHOLD
    BR-U2-CALIB-03: auto_accept is computed but NOT acted on in v1
    BR-U2-CALIB-04: field_flags = fields with confidence < 0.6
    """
    # LLM score: mean confidence of the three required fields (default 0.5 if absent)
    required_confs = [
        field_confidences.get(f, 0.5) for f in _REQUIRED_FIELDS
    ]
    llm_score = sum(required_confs) / len(required_confs)

    overall_score = (
        ocr_overall_confidence * _OCR_WEIGHT
        + llm_score * _LLM_WEIGHT
        + category_overall_confidence * _CLASS_WEIGHT
    )
    overall_score = max(0.0, min(1.0, overall_score))

    auto_accept = overall_score >= auto_accept_threshold

    field_flags = {
        field: conf
        for field, conf in field_confidences.items()
        if conf < _FLAG_THRESHOLD
    }

    component_scores = ComponentScores(
        ocr_score=ocr_overall_confidence,
        llm_score=llm_score,
        class_score=category_overall_confidence,
    )

    internal = InternalConfidenceReport(
        overall_score=overall_score,
        auto_accept=auto_accept,
        component_scores=component_scores,
        field_flags=field_flags,
    )

    # Map to shared_contracts.ConfidenceReport shape
    # All field names from PartialExtractedRecipe that we have confidence data for
    field_confidence_sc = {
        k: max(0.0, min(1.0, v)) for k, v in field_confidences.items()
    }
    extraction_method_sc = {
        k: ExtractionMethod.LLM_EXTRACTED for k in field_confidences
    }
    if "title" in field_confidence_sc:
        # OCR feeds into title confidence — tag it accordingly when high
        if field_confidences.get("title", 0) >= _FLAG_THRESHOLD:
            extraction_method_sc["title"] = ExtractionMethod.OCR_HIGH_CONFIDENCE
        else:
            extraction_method_sc["title"] = ExtractionMethod.OCR_LOW_CONFIDENCE

    sc_report = ConfidenceReport(
        overall_confidence=overall_score,
        field_confidence=field_confidence_sc,
        extraction_method=extraction_method_sc,
        calibrator_version=calibrator_version,
    )

    return internal, sc_report
