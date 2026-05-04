"""MealPlanPayload + PlanRequest — boundary-neutral plan composition.

`MealPlanPayload` is the IP-Internal shape U3 puts on the wire when calling
`/internal/meal-plans/{id}/result`. It is composed by `MealPlanResult`
(CP-Callback wrapper) and persisted by U1 to back the public `MealPlan`
response — never CP-Public itself (FD §7).

`PlanRequest` lives in this module rather than `public/` so the boundary-
neutral pattern from the U0 NFR Design revision applies: the host model
controls aliasing. PublicAPIModel wrappers (`MealPlan`) propagate camelCase
via populate_by_name; the worker's CrossProcessModel (`MealPlanResult`) keeps
snake_case end-to-end (verified by PBT-12).
"""
from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictInt

from shared_contracts._internal.caps import (
    DESCRIPTION_MAX,
    LABEL_LIST_MAX,
    MEAL_PLAN_DAYS_MAX,
)
from shared_contracts.value_objects.label_entry import LabelEntry
from shared_contracts.value_objects.meal_plan_day import MealPlanDay
from shared_contracts.value_objects.shopping_list import ShoppingList


class MealPlanType(StrEnum):
    WEEKDAY_DINNERS = "WEEKDAY_DINNERS"
    FULL_WEEK = "FULL_WEEK"
    BATCH_COOK = "BATCH_COOK"
    OCCASION = "OCCASION"


class PlanRequest(BaseModel):
    """User-supplied parameters for a meal-plan request.

    Boundary-neutral: composes into both the public `MealPlan` and the
    callback `MealPlanPayload`/`MealPlanJob`.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    plan_type: MealPlanType
    target_days: StrictInt = Field(ge=1, le=MEAL_PLAN_DAYS_MAX)
    servings_per_meal: StrictInt = Field(ge=1, le=12)
    dietary_filters: list[LabelEntry] = Field(max_length=LABEL_LIST_MAX)
    cuisine_preferences: list[LabelEntry] = Field(max_length=LABEL_LIST_MAX)
    exclude_recipe_ids: list[UUID] = Field(max_length=200)
    notes: str | None = Field(default=None, max_length=DESCRIPTION_MAX)


class MealPlanPayload(BaseModel):
    """The shape U3 emits to U1 (inner DTO of `MealPlanResult`)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    plan_id: UUID
    request: PlanRequest
    days: list[MealPlanDay] = Field(max_length=MEAL_PLAN_DAYS_MAX)
    shopping_list: ShoppingList
    generated_at: datetime
    plan_llm_version: str
