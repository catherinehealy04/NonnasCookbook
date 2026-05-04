"""PBT-02 — for every cross-process model M and Hypothesis-generated m,
`M.model_validate_json(m.model_dump_json()) == m`.
"""
from __future__ import annotations

import pytest
from hypothesis import given

from shared_contracts.callbacks import ExtractionResult, MealPlanResult
from shared_contracts.jobs import ExtractionJob, MealPlanJob
from shared_contracts.testing.strategies import (
    extraction_job_strategy,
    extraction_result_strategy,
    meal_plan_job_strategy,
    meal_plan_result_strategy,
)


@given(extraction_job_strategy)
def test_extraction_job_round_trip(m: ExtractionJob) -> None:
    assert ExtractionJob.model_validate_json(m.model_dump_json()) == m


@given(meal_plan_job_strategy())
def test_meal_plan_job_round_trip(m: MealPlanJob) -> None:
    assert MealPlanJob.model_validate_json(m.model_dump_json()) == m


@given(extraction_result_strategy())
def test_extraction_result_round_trip(m: ExtractionResult) -> None:
    assert ExtractionResult.model_validate_json(m.model_dump_json()) == m


@given(meal_plan_result_strategy())
def test_meal_plan_result_round_trip(m: MealPlanResult) -> None:
    assert MealPlanResult.model_validate_json(m.model_dump_json()) == m
