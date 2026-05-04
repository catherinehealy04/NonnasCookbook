"""PBT-13 — correctness property for the fast path (DP-U0-PERF-01).

For every concrete CrossProcessModel subclass M and every Hypothesis-
generated valid instance m: `parse_json(m.model_dump_json(), M) == m`.

**Correctness only.** No timing assertions inside the property — wall-clock
budget enforcement lives in `tests/perf/test_validation_latency.py`.
"""
from __future__ import annotations

from hypothesis import given

from shared_contracts.callbacks import ExtractionResult, MealPlanResult
from shared_contracts.jobs import ExtractionJob, MealPlanJob
from shared_contracts.parse import parse_json
from shared_contracts.testing.strategies import (
    extraction_job_strategy,
    extraction_result_strategy,
    meal_plan_job_strategy,
    meal_plan_result_strategy,
)


@given(extraction_job_strategy)
def test_parse_json_round_trip_extraction_job(m: ExtractionJob) -> None:
    assert parse_json(m.model_dump_json(), ExtractionJob) == m


@given(meal_plan_job_strategy())
def test_parse_json_round_trip_meal_plan_job(m: MealPlanJob) -> None:
    assert parse_json(m.model_dump_json(), MealPlanJob) == m


@given(extraction_result_strategy())
def test_parse_json_round_trip_extraction_result(m: ExtractionResult) -> None:
    assert parse_json(m.model_dump_json(), ExtractionResult) == m


@given(meal_plan_result_strategy())
def test_parse_json_round_trip_meal_plan_result(m: MealPlanResult) -> None:
    assert parse_json(m.model_dump_json(), MealPlanResult) == m
