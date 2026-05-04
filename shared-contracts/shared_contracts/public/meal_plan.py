"""MealPlan — public response shape (CP-Public, FD §7).

Composes boundary-neutral value objects (`MealPlanDay`, `ShoppingList`,
`PlanRequest`) — the outer PublicAPIModel wrapper applies camelCase aliasing
to nested fields via populate_by_name propagation.
"""
from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import Field

from shared_contracts._internal.base_models import PublicAPIModel
from shared_contracts._internal.boundary import BoundaryKind
from shared_contracts._internal.caps import MEAL_PLAN_DAYS_MAX
from shared_contracts.value_objects.meal_plan_day import MealPlanDay
from shared_contracts.value_objects.meal_plan_payload import PlanRequest
from shared_contracts.value_objects.shopping_list import ShoppingList


class MealPlan(PublicAPIModel):
    _BOUNDARY = BoundaryKind.CP_PUBLIC

    plan_id: UUID
    request: PlanRequest
    days: list[MealPlanDay] = Field(max_length=MEAL_PLAN_DAYS_MAX)
    shopping_list: ShoppingList
    generated_at: datetime
    plan_llm_version: str
