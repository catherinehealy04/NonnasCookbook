"""Boundary-neutral value objects (LC-U0 value_objects sub-package).

These types are plain `BaseModel` subclasses so they can compose into both
CP-Callback (MealPlanResult) and CP-Public (MealPlan) wrappers without
forcing one boundary's serialisation rules on the other.
"""
from shared_contracts.value_objects.confidence import (
    RECIPE_FIELD_NAMES,
    ConfidenceLevel,
    ConfidenceReport,
    ExtractionMethod,
    level_of,
)
from shared_contracts.value_objects.ingredient import Ingredient
from shared_contracts.value_objects.label_entry import LabelEntry
from shared_contracts.value_objects.meal_plan_day import MealPlanDay, MealSlot
from shared_contracts.value_objects.meal_plan_payload import (
    MealPlanPayload,
    MealPlanType,
    PlanRequest,
)
from shared_contracts.value_objects.shopping_list import (
    ShoppingList,
    ShoppingListItem,
)

__all__ = [
    "RECIPE_FIELD_NAMES",
    "ConfidenceLevel",
    "ConfidenceReport",
    "ExtractionMethod",
    "Ingredient",
    "LabelEntry",
    "MealPlanDay",
    "MealPlanPayload",
    "MealPlanType",
    "MealSlot",
    "PlanRequest",
    "ShoppingList",
    "ShoppingListItem",
    "level_of",
]
