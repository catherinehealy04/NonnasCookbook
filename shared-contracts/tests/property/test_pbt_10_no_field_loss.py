"""PBT-10 — for every cross-process payload, dump→load preserves every field
(catches accidental `extra='ignore'` regressions; complementary to PBT-01)."""
from __future__ import annotations

import json

from hypothesis import given

from shared_contracts.callbacks import ExtractionResult, MealPlanResult
from shared_contracts.jobs import ExtractionJob, MealPlanJob
from shared_contracts.testing.strategies import (
    extraction_job_strategy,
    extraction_result_strategy,
    meal_plan_job_strategy,
    meal_plan_result_strategy,
)


def _check_no_field_loss(model) -> None:
    dumped_json = model.model_dump_json()
    parsed = type(model).model_validate_json(dumped_json)
    # Reflective field-by-field check on the parsed instance.
    for field_name in type(model).model_fields:
        assert getattr(parsed, field_name) == getattr(model, field_name), (
            f"field {field_name} lost in dump/load round-trip"
        )
    # Belt + braces: field set on disk matches model_fields exactly.
    on_wire = set(json.loads(dumped_json).keys())
    expected = set(type(model).model_fields)
    assert on_wire == expected, (
        f"{type(model).__name__}: wire fields {on_wire} != model fields {expected}"
    )


@given(extraction_job_strategy)
def test_extraction_job_no_field_loss(m: ExtractionJob) -> None:
    _check_no_field_loss(m)


@given(meal_plan_job_strategy())
def test_meal_plan_job_no_field_loss(m: MealPlanJob) -> None:
    _check_no_field_loss(m)


@given(extraction_result_strategy())
def test_extraction_result_no_field_loss(m: ExtractionResult) -> None:
    _check_no_field_loss(m)


@given(meal_plan_result_strategy())
def test_meal_plan_result_no_field_loss(m: MealPlanResult) -> None:
    _check_no_field_loss(m)
