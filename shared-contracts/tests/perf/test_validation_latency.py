"""Validation latency benchmark (NFR-U0-PERF-01).

Per-model worst-case payload is parsed via `parse_json` under
pytest-benchmark; the gate is `mean + 2*stddev <= budget` (a regression-
detection threshold rather than true p99 — see NFR-U0-PERF-01 acceptance-
metric note).
"""
from __future__ import annotations

import pytest

from shared_contracts.callbacks import ExtractionResult, MealPlanResult
from shared_contracts.jobs import ExtractionJob, MealPlanJob
from shared_contracts.parse import parse_json

# Budgets in seconds. Tight enough to flag regressions, loose enough to
# survive GitHub Actions noise. Tune from telemetry, not from intuition.
_BUDGETS_S = {
    "ExtractionJob": 0.0010,
    "MealPlanJob": 0.0015,
    "ExtractionResult": 0.0030,
    "MealPlanResult": 0.0050,
}


def _check(benchmark, raw: bytes, cls) -> None:
    benchmark(lambda: parse_json(raw, cls))
    stats = benchmark.stats.stats
    gate = stats.mean + 2 * stats.stddev
    budget = _BUDGETS_S[cls.__name__]
    assert gate <= budget, (
        f"{cls.__name__}: mean+2σ={gate:.6f}s exceeds budget {budget:.6f}s"
    )


def test_extraction_job_latency(benchmark, extraction_job_payload: ExtractionJob) -> None:
    _check(benchmark, extraction_job_payload.model_dump_json().encode(), ExtractionJob)


def test_meal_plan_job_latency(benchmark, meal_plan_job_payload: MealPlanJob) -> None:
    _check(benchmark, meal_plan_job_payload.model_dump_json().encode(), MealPlanJob)


def test_extraction_result_latency(
    benchmark, extraction_result_payload: ExtractionResult
) -> None:
    _check(benchmark, extraction_result_payload.model_dump_json().encode(), ExtractionResult)


def test_meal_plan_result_latency(
    benchmark, meal_plan_result_payload: MealPlanResult
) -> None:
    _check(benchmark, meal_plan_result_payload.model_dump_json().encode(), MealPlanResult)
