"""correlation_fields tests (NFR-U0-OBS-02, DP-U0-OBS-01).

Per-typed-exception `_extra_log_fields()` coverage already lives in
test_typed_exceptions.py.
"""
from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

import pytest
from pydantic import BaseModel

from shared_contracts.callbacks import MealPlanResult
from shared_contracts.jobs import ExtractionJob
from shared_contracts.logging import correlation_fields
from shared_contracts.value_objects import (
    MealPlanDay,
    MealPlanPayload,
    MealPlanType,
    PlanRequest,
    ShoppingList,
)


def _extraction_job() -> ExtractionJob:
    return ExtractionJob(
        schema_version="1.0.0",
        job_id=uuid4(),
        idempotency_key=uuid4(),
        recipe_id=uuid4(),
        scan_paths=["s3://bucket/scan-1.png"],
        requested_by_user_id=uuid4(),
        requested_at=datetime.now(timezone.utc),
        attempt=1,
        correlation_id=uuid4(),
    )


def _meal_plan_result() -> MealPlanResult:
    plan_request = PlanRequest(
        plan_type=MealPlanType.WEEKDAY_DINNERS,
        target_days=5,
        servings_per_meal=2,
        dietary_filters=[],
        cuisine_preferences=[],
        exclude_recipe_ids=[],
        notes=None,
    )
    payload = MealPlanPayload(
        plan_id=uuid4(),
        request=plan_request,
        days=[MealPlanDay(day_index=0, meals=[])],
        shopping_list=ShoppingList(items=[], generated_at=datetime.now(timezone.utc)),
        generated_at=datetime.now(timezone.utc),
        plan_llm_version="llama3:8b",
    )
    return MealPlanResult(
        schema_version="1.0.0",
        job_id=uuid4(),
        idempotency_key=uuid4(),
        plan_id=payload.plan_id,
        plan=payload,
        candidate_recipe_ids=[],
        plan_llm_version="llama3:8b",
        rag_retriever_version="bge-small-1.5",
        completed_at=datetime.now(timezone.utc),
        duration_ms=1234,
        correlation_id=uuid4(),
    )


def test_correlation_fields_for_extraction_job() -> None:
    job = _extraction_job()
    fields = correlation_fields(job)
    assert set(fields) == {"correlation_id", "job_id", "model_name", "schema_version"}
    assert fields["correlation_id"] == str(job.correlation_id)
    assert fields["job_id"] == str(job.job_id)
    assert fields["model_name"] == "ExtractionJob"
    assert fields["schema_version"] == "1.0.0"


def test_correlation_fields_for_meal_plan_result() -> None:
    result = _meal_plan_result()
    fields = correlation_fields(result)
    assert fields["model_name"] == "MealPlanResult"
    assert fields["correlation_id"] == str(result.correlation_id)
    assert fields["job_id"] == str(result.job_id)


def test_correlation_fields_rejects_non_cross_process_model() -> None:
    class _Plain(BaseModel):
        x: int

    with pytest.raises(TypeError, match="not a cross-process model"):
        correlation_fields(_Plain(x=1))


def test_mixin_method_delegates_to_free_function() -> None:
    job = _extraction_job()
    assert job.correlation_fields() == correlation_fields(job)
