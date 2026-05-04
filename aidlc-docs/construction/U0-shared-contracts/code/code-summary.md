# U0 Shared Contracts — Code Summary

Generated at: Code Generation Part 2 completion, 2026-05-03.

## Application modules (`shared-contracts/shared_contracts/`)

| Module | Description |
|---|---|
| `__init__.py` | Curated public re-export surface (all 50+ names consumers import) |
| `parse.py` | `parse_json[T]` fast-path helper (DP-U0-PERF-01, X-NFRD-03) |
| `logging.py` | `correlation_fields(model)` and `error_context(exc)` structured-log helpers (DP-U0-OBS-01..02) |
| `_internal/boundary.py` | `BoundaryKind` StrEnum: CP_QUEUE, CP_CALLBACK, CP_PUBLIC, IP_INTERNAL |
| `_internal/base_models.py` | `CrossProcessModel`, `PublicAPIModel`, `CorrelatableMixin` boundary base classes (DP-U0-CFG-01) |
| `_internal/caps.py` | Field-size constants; `MAX_PAYLOAD_BYTES` re-exported publicly (DP-U0-SEC-02, X-NFRD-01) |
| `_internal/patterns.py` | `BoundedPattern` dataclass + anchored regex inventory: KEBAB_CASE, SEMVER, LABEL_VALUE, URL_HTTPS (DP-U0-SEC-01) |
| `_internal/version.py` | `VersionEnvelope`, `parse_version`, `is_major_match`, `is_minor_compatible` (BR-BASE-01..06) |
| `errors/codes.py` | `ErrorCode` StrEnum + `ERROR_CODE_STATUS_MAP` (DP-U0-ERR-02, BR-ERR-02) |
| `errors/base.py` | `U0Error`, `SchemaError`, `RegistryError` root and intermediate categories (DP-U0-ERR-01) |
| `errors/schema.py` | `SchemaVersionMismatchError`, `SchemaEnvelopeMissingError`, `SchemaCompatibilityError` |
| `errors/registry.py` | `UnknownLabelError`, `DeprecatedLabelEmittedError`, `UnknownRegistryVersionError` |
| `errors/validation.py` | `ContractValidationError` + `from_pydantic` classmethod (wraps pydantic.ValidationError) |
| `errors/response.py` | `ErrorResponse(PublicAPIModel)` — the single wire-level error shape (BR-ERR-01..03) |
| `errors/__init__.py` | Re-exports for the errors package |
| `registry/snapshot.py` | `RegistrySnapshot` frozen dataclass with O(1) `is_known` / `is_deprecated` |
| `registry/loader.py` | `LabelRegistry`, `REGISTRY` (eager module-load), `load_from_directory` (test seam) |
| `registry/data/cuisine.yaml` | Seed registry: 11 cuisine values at 1.0.0 |
| `registry/data/diet.yaml` | Seed registry: 5 dietary values at 1.0.0 |
| `registry/data/meal_type.yaml` | Seed registry: 5 meal-type values at 1.0.0 |
| `registry/__init__.py` | Re-exports: REGISTRY, LabelRegistry, RegistrySnapshot, load_from_directory |
| `value_objects/label_entry.py` | `LabelEntry` plain BaseModel (BR-VO-02) |
| `value_objects/ingredient.py` | `Ingredient` plain BaseModel (BR-VO-01, Q9:B) |
| `value_objects/confidence.py` | `ConfidenceReport`, `ConfidenceLevel`, `ExtractionMethod`, `level_of` (BR-VO-03..04, BR-CONF-02) |
| `value_objects/meal_plan_day.py` | `MealPlanDay`, `MealSlot` boundary-neutral value objects |
| `value_objects/shopping_list.py` | `ShoppingList`, `ShoppingListItem` boundary-neutral value objects |
| `value_objects/meal_plan_payload.py` | `MealPlanPayload`, `PlanRequest`, `MealPlanType` |
| `value_objects/__init__.py` | Re-exports for value_objects package |
| `jobs/extraction_job.py` | `ExtractionJob(CrossProcessModel, CorrelatableMixin)` CP-Queue (S-04) |
| `jobs/meal_plan_job.py` | `MealPlanJob(CrossProcessModel, CorrelatableMixin)` CP-Queue (S-11) |
| `jobs/__init__.py` | Re-exports for jobs package |
| `callbacks/extraction_result.py` | `ExtractionResult(CrossProcessModel, CorrelatableMixin)`, `PartialExtractedRecipe` CP-Callback (S-05, S-06) |
| `callbacks/meal_plan_result.py` | `MealPlanResult(CrossProcessModel, CorrelatableMixin)` CP-Callback (S-12, S-13) |
| `callbacks/__init__.py` | Re-exports for callbacks package |
| `public/recipe.py` | `RecipeSummary`, `RecipeDetail` CP-Public; `Recipe` IP-Internal; `ProcessingStatus`, `ReviewStatus` enums |
| `public/meal_plan.py` | `MealPlan(PublicAPIModel)` CP-Public (S-12) |
| `public/__init__.py` | Re-exports for public package |
| `testing/__init__.py` | Empty marker (extras-only package) |
| `testing/strategies.py` | Hypothesis strategies for all cross-process models and value objects (DP-U0-TEST-01, X-NFRD-04) |

## Tests (`shared-contracts/tests/`)

| Test file | What it covers |
|---|---|
| `unit/test_internal_patterns.py` | BoundedPattern: oversize reject, mismatch reject, per-named-pattern accept/reject table |
| `unit/test_internal_version.py` | parse_version, is_major_match, is_minor_compatible, VersionEnvelope rejection |
| `unit/test_internal_caps.py` | MAX_PAYLOAD_BYTES sentinel, cap sanity bounds |
| `unit/test_typed_exceptions.py` | Each typed exception: .code, _extra_log_fields(), to_log_fields(), X-NFRD-02 |
| `unit/test_error_response_schema.py` | ErrorResponse JSON Schema includes every ErrorCode; camelCase alias on wire |
| `unit/test_registry_loader.py` | Happy path, deprecated entries, malformed YAML, schema violations, sha256 fixity, production smoke |
| `unit/test_registry_complexity.py` | is_known O(1) complexity gate (NFR-U0-MEM-03, build-breaking) |
| `unit/test_parse_json.py` | parse_json: happy path, malformed JSON, schema-violating JSON → ContractValidationError |
| `unit/test_correlation_fields.py` | correlation_fields for ExtractionJob + MealPlanResult; TypeError for non-cross-process; mixin delegates |
| `unit/test_public_surface.py` | Every curated name importable from shared_contracts; __all__ matches |
| `unit/test_pyproject_runtime_deps.py` | Runtime deps subset of {pydantic, PyYAML}; Python 3.12 pin |
| `property/test_pbt_01_extra_forbid.py` | PBT-01: every CrossProcessModel subclass has extra='forbid' |
| `property/test_pbt_02_round_trip.py` | PBT-02: model_validate_json(model_dump_json()) == m for all cross-process models |
| `property/test_pbt_03_confidence_bounds.py` | PBT-03: every ConfidenceReport field confidence in [0.0, 1.0] |
| `property/test_pbt_07_level_of.py` | PBT-07: level_of monotone + threshold table |
| `property/test_pbt_08_ingredient.py` | PBT-08: Ingredient name/raw non-empty, quantity >= 0 |
| `property/test_pbt_09_label_entry.py` | PBT-09: active registry labels validate; unknown labels rejected |
| `property/test_pbt_10_no_field_loss.py` | PBT-10: dump→load preserves every field (catches accidental extra='ignore') |
| `property/test_pbt_11_strict_marker.py` | PBT-11: int/float/bool fields carry Strict; UUID/datetime/Enum must not |
| `property/test_pbt_12_boundary_leak.py` | PBT-12: MealPlanResult emits snake_case only; rejects camelCase input |
| `property/test_pbt_13_fast_path.py` | PBT-13: parse_json round-trip correctness for all cross-process models |
| `perf/test_validation_latency.py` | NFR-U0-PERF-01: mean+2σ validation budget per model |
| `perf/test_validation_linearity.py` | NFR-U0-PERF-02: no super-linear scaling of validation |
| `perf/test_registry_memory.py` | NFR-U0-MEM-01..02: registry module-load and steady-state memory budgets |
| `perf/test_registry_lookup_perf.py` | NFR-U0-MEM-03: advisory is_known per-call benchmark |

## Tools (`shared-contracts/tools/`)

| Tool | Purpose |
|---|---|
| `check_regex.py` | AST-walks `_internal/patterns.py`; asserts anchored, no nested quantifiers |
| `validate_registry.py` | Schema check + sha256 fixity on registry YAML |
| `snapshot_schema.py` | Emits deterministic JSON schema snapshot to `tools/_release_snapshots/{version}.json` |
| `validate_release.py` | Shape-diff against previous tag snapshot; first-release baseline mode |
| `release.sh` | Driver: validate_release → CHANGELOG entry → optional migration guide |
