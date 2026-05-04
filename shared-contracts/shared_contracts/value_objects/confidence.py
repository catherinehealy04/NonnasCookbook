"""ConfidenceReport, ConfidenceLevel, level_of (Q4:D, BR-VO-03..04, PBT-07).

Boundary: plain BaseModel (IP-Internal).
"""
from __future__ import annotations

from enum import StrEnum
from typing import Final

from pydantic import BaseModel, ConfigDict, Field, model_validator


class ExtractionMethod(StrEnum):
    """Per-field provenance for `ConfidenceReport.extraction_method`."""

    OCR_HIGH_CONFIDENCE = "OCR_HIGH_CONFIDENCE"
    OCR_LOW_CONFIDENCE = "OCR_LOW_CONFIDENCE"
    LLM_EXTRACTED = "LLM_EXTRACTED"
    CLASSIFIER_PREDICTED = "CLASSIFIER_PREDICTED"
    ADMIN_EDITED = "ADMIN_EDITED"
    MISSING = "MISSING"


class ConfidenceLevel(StrEnum):
    """Coarse bucketing of `overall_confidence` (computed, not stored)."""

    HIGH = "HIGH"
    MEDIUM = "MEDIUM"
    LOW = "LOW"


# BR-CONF-02: thresholds live in exactly one place. Owners moving them
# must update PBT-07 in the same change.
_HIGH_THRESHOLD: Final = 0.85
_MEDIUM_THRESHOLD: Final = 0.60


def level_of(f: float) -> ConfidenceLevel:
    """Map a calibrated confidence float in [0.0, 1.0] to a ConfidenceLevel.

    Monotonically non-decreasing in `f` (PBT-07).
    """
    if not (0.0 <= f <= 1.0):
        raise ValueError(f"confidence must be in [0.0, 1.0]; got {f!r}")
    if f >= _HIGH_THRESHOLD:
        return ConfidenceLevel.HIGH
    if f >= _MEDIUM_THRESHOLD:
        return ConfidenceLevel.MEDIUM
    return ConfidenceLevel.LOW


# BR-VO-04: ConfidenceReport keys are stable, drawn from the field names of
# PartialExtractedRecipe (excluding metadata fields). Hard-coded here to keep
# this module dependency-free; PartialExtractedRecipe lives downstream and
# changing one without the other is caught by the BR-VO-04 model validator.
RECIPE_FIELD_NAMES: Final[frozenset[str]] = frozenset(
    {
        "title",
        "description",
        "ingredients",
        "instructions",
        "cuisine",
        "course",
        "dietary",
        "season",
        "servings",
        "cook_time_minutes",
        "prep_time_minutes",
    }
)


class ConfidenceReport(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    overall_confidence: float = Field(ge=0.0, le=1.0)
    field_confidence: dict[str, float]
    extraction_method: dict[str, ExtractionMethod]
    calibrator_version: str

    @model_validator(mode="after")
    def _check_invariants(self) -> "ConfidenceReport":
        # BR-VO-03: every field_confidence value also bounded.
        for key, value in self.field_confidence.items():
            if not (0.0 <= value <= 1.0):
                raise ValueError(
                    f"field_confidence[{key!r}] must be in [0.0, 1.0]; got {value!r}"
                )

        # BR-VO-04: keys are drawn from RECIPE_FIELD_NAMES (and the two dicts
        # have the same key set, so per-field UI display is predictable).
        fc_keys = set(self.field_confidence)
        em_keys = set(self.extraction_method)
        if fc_keys != em_keys:
            raise ValueError(
                "field_confidence and extraction_method must share the same key set"
            )
        unknown = fc_keys - RECIPE_FIELD_NAMES
        if unknown:
            raise ValueError(
                f"unknown confidence keys (not in RECIPE_FIELD_NAMES): {sorted(unknown)}"
            )
        return self
