"""MealPlanJob — Frontend → planner-worker enqueue payload (CP-Queue, FD §6)."""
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
from shared_contracts.value_objects.meal_plan_payload import PlanRequest


class MealPlanJob(CrossProcessModel, CorrelatableMixin):
    _BOUNDARY = BoundaryKind.CP_QUEUE

    schema_version: SchemaVersionStr
    job_id: UUID
    idempotency_key: UUID
    plan_id: UUID
    request: PlanRequest
    requested_by_user_id: UUID
    requested_at: datetime
    attempt: StrictInt = Field(ge=1)
    correlation_id: UUID
