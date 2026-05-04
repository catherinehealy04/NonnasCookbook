# shared-contracts

The U0 Shared Contracts library for NonnasCookbook. Pydantic v2 models, a label registry, typed exceptions, and a small set of helpers (`parse_json`, `correlation_fields`, `error_context`) used by every other unit (U1 backend, U2 extraction worker, U3 meal-plan worker, U6 model artefacts).

## Install (development)

```bash
uv sync
```

## Install (consumer with test strategies)

```bash
pip install shared-contracts[testing]
```

## What's in the box

- `shared_contracts.jobs` — CP-Queue payloads (`ExtractionJob`, `MealPlanJob`)
- `shared_contracts.callbacks` — CP-Callback payloads (`ExtractionResult`, `MealPlanResult`)
- `shared_contracts.public` — CP-Public REST DTOs (`RecipeSummary`, `RecipeDetail`, `MealPlan`)
- `shared_contracts.value_objects` — IP-Internal value objects (`MealPlanDay`, `Ingredient`, `LabelEntry`, …)
- `shared_contracts.registry` — `LabelRegistry`, eager-loaded at import
- `shared_contracts.errors` — `ErrorCode` `StrEnum`, `ErrorResponse`, typed exception hierarchy
- `shared_contracts.parse` — `parse_json[T]` fast-path JSON parser
- `shared_contracts.logging` — `correlation_fields(model)`, `error_context(exc)`
- `shared_contracts.testing.strategies` — Hypothesis strategies for downstream tests (extras-only)

See `aidlc-docs/construction/U0-shared-contracts/` for design docs.
