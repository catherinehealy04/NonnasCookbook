"""Validation linearity check (NFR-U0-PERF-02).

Sample at increasing payload sizes; assert per-byte cost does not grow
super-linearly. The check is a robustness floor (catches O(n²) regressions)
rather than a precise scaling law.
"""
from __future__ import annotations

import time
from datetime import datetime, timezone
from uuid import uuid4

import pytest

from shared_contracts.callbacks import ExtractionResult
from shared_contracts.parse import parse_json
from shared_contracts.value_objects import (
    ConfidenceReport,
    ExtractionMethod,
    Ingredient,
    LabelEntry,
    RECIPE_FIELD_NAMES,
)
from shared_contracts.callbacks import PartialExtractedRecipe


def _make_payload(n_ingredients: int) -> bytes:
    fields = sorted(RECIPE_FIELD_NAMES)
    extracted = PartialExtractedRecipe(
        title="t",
        description="d",
        ingredients=[
            Ingredient(name=f"ingredient-{i}", quantity=1.0, unit="g", raw=f"raw {i}")
            for i in range(n_ingredients)
        ],
        instructions=[f"step {i}" for i in range(min(n_ingredients, 200))],
        cuisine=[LabelEntry(dimension="cuisine", value="italian", registry_version="1.0.0")],
        course=None,
        dietary=None,
        season=None,
        servings=4,
        cook_time_minutes=30,
        prep_time_minutes=10,
    )
    confidence = ConfidenceReport(
        overall_confidence=0.9,
        field_confidence={k: 0.9 for k in fields},
        extraction_method={k: ExtractionMethod.LLM_EXTRACTED for k in fields},
        calibrator_version="calibrator-1.0",
    )
    payload = ExtractionResult(
        schema_version="1.0.0",
        job_id=uuid4(),
        idempotency_key=uuid4(),
        recipe_id=uuid4(),
        extracted=extracted,
        confidence=confidence,
        classifier_version="c-1",
        extraction_llm_version="l-1",
        completed_at=datetime.now(timezone.utc),
        duration_ms=1234,
        correlation_id=uuid4(),
    )
    return payload.model_dump_json().encode()


def _time_parse(raw: bytes, iters: int) -> float:
    start = time.perf_counter()
    for _ in range(iters):
        parse_json(raw, ExtractionResult)
    return time.perf_counter() - start


def test_validation_is_linear_or_better() -> None:
    small = _make_payload(10)
    big = _make_payload(80)  # 8x

    # Warm up.
    _time_parse(small, 100)
    _time_parse(big, 100)

    iters = 1_000
    t_small = _time_parse(small, iters)
    t_big = _time_parse(big, iters)

    # Linear would predict ~8x; allow 20x for CI noise (catches O(n^2) which
    # would be 64x).
    assert t_big < 20 * t_small, (
        f"validation appears super-linear: t_small={t_small:.4f}s, t_big={t_big:.4f}s"
    )
