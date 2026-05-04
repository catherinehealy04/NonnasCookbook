"""MealPlanResult — worker → POST /internal/meal-plans/{plan_id}/result
(CP-Callback, FD §8). Wraps `MealPlanPayload` (IP-Internal); never wraps the
public `MealPlan`."""
from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import Field, StrictInt

from shared_contracts._internal.base_models import (
    CorrelatableMixin,
    CrossProcessModel,
)
from shared_contracts._internal.boundary import BoundaryKind
from shared_contracts._internal.version import SchemaVersionStr
from shared_contracts.value_objects.meal_plan_payload import MealPlanPayload


class MealPlanResult(CrossProcessModel, CorrelatableMixin):
    _BOUNDARY = BoundaryKind.CP_CALLBACK

    schema_version: SchemaVersionStr
    job_id: UUID
    idempotency_key: UUID
    plan_id: UUID
    plan: MealPlanPayload
    candidate_recipe_ids: list[UUID] = Field(max_length=500)
    plan_llm_version: str
    rag_retriever_version: str
    completed_at: datetime
    duration_ms: StrictInt = Field(ge=0)
    correlation_id: UUID
