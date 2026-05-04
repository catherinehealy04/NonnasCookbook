"""Ingredient — structured + raw line preserved (Q9:B, BR-VO-01).

Boundary: plain BaseModel (IP-Internal).
"""
from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, field_validator

from shared_contracts._internal.caps import (
    INGREDIENT_NAME_MAX,
    INGREDIENT_RAW_MAX,
)


class Ingredient(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    name: str = Field(min_length=1, max_length=INGREDIENT_NAME_MAX)
    quantity: float | None = None
    unit: str | None = None
    raw: str = Field(min_length=1, max_length=INGREDIENT_RAW_MAX)

    @field_validator("name", "raw")
    @classmethod
    def _non_empty_after_strip(cls, v: str) -> str:
        if not v.strip():
            raise ValueError("must be non-empty after strip()")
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
