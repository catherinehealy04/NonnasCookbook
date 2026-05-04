# U0 Public API Surface

All consumer imports go through `shared_contracts` (the package root) or
`shared_contracts.testing` (extras). Sub-package paths work but are not part
of the SemVer surface.

## Install

```bash
# runtime only
uv add shared-contracts

# with Hypothesis strategies (for test files)
uv add "shared-contracts[testing]"
```

## Import cheat-sheet

```python
# ── Jobs (CP-Queue) ───────────────────────────────────────────────────────
from shared_contracts import ExtractionJob, MealPlanJob

# ── Callbacks (CP-Callback) ───────────────────────────────────────────────
from shared_contracts import ExtractionResult, MealPlanResult, PartialExtractedRecipe

# ── Public DTOs (CP-Public) ───────────────────────────────────────────────
from shared_contracts import RecipeSummary, RecipeDetail, MealPlan

# ── Canonical post-approval shape (IP-Internal) ───────────────────────────
from shared_contracts import Recipe

# ── Value objects (boundary-neutral) ─────────────────────────────────────
from shared_contracts import (
    Ingredient, LabelEntry, ConfidenceReport, ConfidenceLevel,
    ExtractionMethod, MealPlanDay, MealSlot, ShoppingList, ShoppingListItem,
    MealPlanPayload, PlanRequest, MealPlanType,
)

# ── Errors ────────────────────────────────────────────────────────────────
from shared_contracts import (
    ErrorCode, ErrorResponse, ERROR_CODE_STATUS_MAP,
    U0Error, SchemaError, RegistryError,
    SchemaVersionMismatchError, SchemaEnvelopeMissingError, SchemaCompatibilityError,
    UnknownLabelError, DeprecatedLabelEmittedError, UnknownRegistryVersionError,
    ContractValidationError,
)

# ── Registry ──────────────────────────────────────────────────────────────
from shared_contracts import REGISTRY, LabelRegistry, RegistrySnapshot

# ── Helpers ───────────────────────────────────────────────────────────────
from shared_contracts import parse_json, correlation_fields, error_context, level_of

# ── Caps + boundary marker ────────────────────────────────────────────────
from shared_contracts import MAX_PAYLOAD_BYTES, BoundaryKind

# ── Status enums ──────────────────────────────────────────────────────────
from shared_contracts import ProcessingStatus, ReviewStatus

# ── Test strategies (extras only) ────────────────────────────────────────
from shared_contracts.testing.strategies import (
    extraction_job_strategy,
    extraction_result_strategy,
    meal_plan_job_strategy,
    meal_plan_result_strategy,
    label_entry_strategy,
    ingredient_strategy,
    confidence_report_strategy,
)
```

## Cross-unit obligations for consumers (X-NFRD-01..05)

| ID | What U1/U2/U3 must do |
|---|---|
| X-NFRD-01 | Body-size middleware reads `MAX_PAYLOAD_BYTES` — no local copy |
| X-NFRD-02 | RequestValidationError handler translates pydantic.ValidationError independently of U0 exceptions |
| X-NFRD-03 | Use `parse_json[T]` for all cross-process JSON inputs |
| X-NFRD-04 | Import Hypothesis strategies from `shared_contracts.testing.strategies` |
| X-NFRD-05 | Emit `<unit>_u0_<exc_name>_total` counter for every U0 typed exception caught |
