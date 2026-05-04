"""ShoppingList, ShoppingListItem — boundary-neutral value objects (FD §7).

Plain BaseModel — composes into both `MealPlanPayload` (CP-Callback) and
`MealPlan` (CP-Public).
"""
from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from shared_contracts._internal.caps import (
    INGREDIENT_RAW_MAX,
    SHOPPING_ITEM_NAME_MAX,
    SHOPPING_LIST_MAX,
)


class ShoppingListItem(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str = Field(min_length=1, max_length=SHOPPING_ITEM_NAME_MAX)
    quantity: float | None = None
    unit: str | None = None
    source_recipe_ids: list[UUID]
    raw_lines: list[str]

    @field_validator("name")
    @classmethod
    def _name_non_empty_after_strip(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("name must be non-empty after strip()")
        return v

    @field_validator("quantity")
    @classmethod
    def _quantity_non_negative(cls, v: float | None) -> float | None:
        if v is not None and v < 0:
            raise ValueError("quantity must be >= 0")
        return v

    @field_validator("unit")
    @classmethod
    def _unit_normalised(cls, v: str | None) -> str | None:
        if v is None:
            return None
        normalised = v.strip().lower()
        if not normalised:
            raise ValueError("unit must be non-empty after strip()")
        return normalised

    @field_validator("raw_lines")
    @classmethod
    def _raw_lines_bounded(cls, v: list[str]) -> list[str]:
        for line in v:
            if len(line) > INGREDIENT_RAW_MAX:
                raise ValueError("raw_lines entry exceeds INGREDIENT_RAW_MAX")
        return v


class ShoppingList(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    items: list[ShoppingListItem] = Field(max_length=SHOPPING_LIST_MAX)
    generated_at: datetime
