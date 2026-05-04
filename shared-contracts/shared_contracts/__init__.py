"""shared_contracts — U0 public surface (LC-U0 §3 curated re-export list).

Consumers (U1, U2, U3, U6) import everything from this top-level package.
Sub-package paths exist but are not part of the SemVer surface.
"""
from shared_contracts._internal.boundary import BoundaryKind
from shared_contracts._internal.caps import MAX_PAYLOAD_BYTES
from shared_contracts.callbacks import (
    ExtractionResult,
    MealPlanResult,
    PartialExtractedRecipe,
)
from shared_contracts.errors import (
    ERROR_CODE_STATUS_MAP,
    ContractValidationError,
    DeprecatedLabelEmittedError,
    ErrorCode,
    ErrorResponse,
    RegistryError,
    SchemaCompatibilityError,
    SchemaEnvelopeMissingError,
    SchemaError,
    SchemaVersionMismatchError,
    U0Error,
    UnknownLabelError,
    UnknownRegistryVersionError,
)
from shared_contracts.jobs import ExtractionJob, MealPlanJob
from shared_contracts.logging import correlation_fields, error_context
from shared_contracts.parse import parse_json
from shared_contracts.public import (
    MealPlan,
    ProcessingStatus,
    Recipe,
    RecipeDetail,
    RecipeSummary,
    ReviewStatus,
)
from shared_contracts.registry import REGISTRY, LabelRegistry, RegistrySnapshot
from shared_contracts.value_objects import (
    ConfidenceLevel,
    ConfidenceReport,
    ExtractionMethod,
    Ingredient,
    LabelEntry,
    MealPlanDay,
    MealPlanPayload,
    MealPlanType,
    MealSlot,
    PlanRequest,
    ShoppingList,
    ShoppingListItem,
    level_of,
)

__all__ = [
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
]
