"""Worst-case payload fixtures for the `perf` CI job."""
from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

import pytest

from shared_contracts.callbacks import ExtractionResult, MealPlanResult
from shared_contracts.jobs import ExtractionJob, MealPlanJob
from shared_contracts.value_objects import (
    ConfidenceReport,
    ExtractionMethod,
    Ingredient,
    LabelEntry,
    MealPlanDay,
    MealPlanPayload,
    MealPlanType,
    MealSlot,
    PlanRequest,
    RECIPE_FIELD_NAMES,
    ShoppingList,
    ShoppingListItem,
)
from shared_contracts.callbacks import PartialExtractedRecipe


@pytest.fixture(scope="session")
def extraction_job_payload() -> ExtractionJob:
    return ExtractionJob(
        schema_version="1.0.0",
        job_id=uuid4(),
        idempotency_key=uuid4(),
        recipe_id=uuid4(),
        scan_paths=[f"s3://bucket/scan-{i}.png" for i in range(20)],
        requested_by_user_id=uuid4(),
        requested_at=datetime.now(timezone.utc),
        attempt=1,
        correlation_id=uuid4(),
    )


@pytest.fixture(scope="session")
def extraction_result_payload() -> ExtractionResult:
    fields = sorted(RECIPE_FIELD_NAMES)
    confidence = ConfidenceReport(
        overall_confidence=0.9,
        field_confidence={k: 0.9 for k in fields},
        extraction_method={k: ExtractionMethod.LLM_EXTRACTED for k in fields},
        calibrator_version="calibrator-1.0",
    )
    extracted = PartialExtractedRecipe(
        title="Big Title",
        description="A long description " * 20,
        ingredients=[
            Ingredient(name=f"ingredient-{i}", quantity=1.0, unit="g", raw=f"raw line {i}")
            for i in range(40)
        ],
        instructions=[f"Do step {i} carefully." for i in range(40)],
        cuisine=[LabelEntry(dimension="cuisine", value="italian", registry_version="1.0.0")],
        course=None,
        dietary=[LabelEntry(dimension="diet", value="vegan", registry_version="1.0.0")],
        season=None,
        servings=4,
        cook_time_minutes=45,
        prep_time_minutes=20,
    )
    return ExtractionResult(
        schema_version="1.0.0",
        job_id=uuid4(),
        idempotency_key=uuid4(),
        recipe_id=uuid4(),
        extracted=extracted,
        confidence=confidence,
        classifier_version="classifier-1.0",
        extraction_llm_version="llm-1.0",
        completed_at=datetime.now(timezone.utc),
        duration_ms=1234,
        correlation_id=uuid4(),
    )


@pytest.fixture(scope="session")
def meal_plan_result_payload() -> MealPlanResult:
    plan_request = PlanRequest(
        plan_type=MealPlanType.FULL_WEEK,
        target_days=7,
        servings_per_meal=4,
        dietary_filters=[
            LabelEntry(dimension="diet", value="vegan", registry_version="1.0.0")
        ],
        cuisine_preferences=[
            LabelEntry(dimension="cuisine", value="italian", registry_version="1.0.0")
        ],
        exclude_recipe_ids=[uuid4() for _ in range(5)],
        notes="Worst-case payload",
    )
    days = [
        MealPlanDay(
            day_index=i,
            meals=[MealSlot(slot="dinner", recipe_id=uuid4(), servings=4) for _ in range(4)],
        )
        for i in range(7)
    ]
    items = [
        ShoppingListItem(
            name=f"item-{i}",
            quantity=2.0,
            unit="g",
            source_recipe_ids=[uuid4()],
            raw_lines=["raw"],
        )
        for i in range(50)
    ]
    payload = MealPlanPayload(
        plan_id=uuid4(),
        request=plan_request,
        days=days,
        shopping_list=ShoppingList(items=items, generated_at=datetime.now(timezone.utc)),
        generated_at=datetime.now(timezone.utc),
        plan_llm_version="llama3:8b",
    )
    return MealPlanResult(
        schema_version="1.0.0",
        job_id=uuid4(),
        idempotency_key=uuid4(),
        plan_id=payload.plan_id,
        plan=payload,
        candidate_recipe_ids=[uuid4() for _ in range(20)],
        plan_llm_version=payload.plan_llm_version,
        rag_retriever_version="bge-small-1.5",
        completed_at=datetime.now(timezone.utc),
        duration_ms=4567,
        correlation_id=uuid4(),
    )


@pytest.fixture(scope="session")
def meal_plan_job_payload(meal_plan_result_payload: MealPlanResult) -> MealPlanJob:
    return MealPlanJob(
        schema_version="1.0.0",
        job_id=uuid4(),
        idempotency_key=uuid4(),
        plan_id=meal_plan_result_payload.plan_id,
        request=meal_plan_result_payload.plan.request,
        requested_by_user_id=uuid4(),
        requested_at=datetime.now(timezone.utc),
        attempt=1,
        correlation_id=uuid4(),
    )
