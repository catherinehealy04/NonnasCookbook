"""MealPlanDay, MealSlot — boundary-neutral value objects (FD §7).

Plain BaseModel — composes into both `MealPlanPayload` (CP-Callback) and
`MealPlan` (CP-Public) without inheriting boundary-specific styling.
"""
from __future__ import annotations

from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, StrictInt

from shared_contracts._internal.caps import (
    IDENTIFIER_MAX,
    MEAL_SLOTS_PER_DAY_MAX,
)


class MealSlot(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    slot: str = Field(min_length=1, max_length=IDENTIFIER_MAX)
    recipe_id: UUID
    servings: StrictInt = Field(ge=1)
    notes: str | None = None


class MealPlanDay(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    day_index: StrictInt = Field(ge=0)
    meals: list[MealSlot] = Field(min_length=0, max_length=MEAL_SLOTS_PER_DAY_MAX)
