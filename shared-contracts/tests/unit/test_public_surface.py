"""Public-surface tests (LC-U0-NFR §3 curated re-export list).

Asserts every name in the curated list is importable from `shared_contracts`
directly and that `__all__` matches the curated list exactly.
"""
from __future__ import annotations

import shared_contracts

_EXPECTED = {
    # Boundary marker
    "BoundaryKind",
    # Caps
    "MAX_PAYLOAD_BYTES",
    # Errors
    "ERROR_CODE_STATUS_MAP",
    "ContractValidationError",
    "DeprecatedLabelEmittedError",
    "ErrorCode",
    "ErrorResponse",
    "RegistryError",
    "SchemaCompatibilityError",
    "SchemaEnvelopeMissingError",
    "SchemaError",
    "SchemaVersionMismatchError",
    "U0Error",
    "UnknownLabelError",
    "UnknownRegistryVersionError",
    # Jobs
    "ExtractionJob",
    "MealPlanJob",
    # Callbacks
    "ExtractionResult",
    "MealPlanResult",
    "PartialExtractedRecipe",
    # Public DTOs + canonical Recipe
    "MealPlan",
    "ProcessingStatus",
    "Recipe",
    "RecipeDetail",
    "RecipeSummary",
    "ReviewStatus",
    # Value objects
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
    # Registry
    "REGISTRY",
    "LabelRegistry",
    "RegistrySnapshot",
    # Helpers
    "correlation_fields",
    "error_context",
    "parse_json",
}


def test_all_expected_names_importable() -> None:
    missing = sorted(name for name in _EXPECTED if not hasattr(shared_contracts, name))
    assert not missing, f"missing public names: {missing}"


def test_all_matches_curated_list() -> None:
    assert set(shared_contracts.__all__) == _EXPECTED
