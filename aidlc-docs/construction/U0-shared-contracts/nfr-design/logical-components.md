# U0 Shared Contracts — Logical Components

This document records the **package layout** and **logical components** that host the patterns from `nfr-design-patterns.md`. It is the bridge between "what the package does" (functional design) and "how the source tree is organised" (code generation).

Component IDs use `LC-U0-<n>` (Logical Component, U0).

---

## 1. Package Layout (Q1:B)

```text
shared-contracts/                          # repo root for the package
├── pyproject.toml                         # build + deps + lockfile reference
├── uv.lock                                # committed; deterministic builds
├── README.md
├── CHANGELOG.md                           # NFR-U0-MAINT-06
├── docs/
│   └── migrations/                        # NFR-U0-EVO-02; auto-templated
│       └── 1-to-2.md                      # (example for first major bump)
├── tools/
│   ├── check_regex.py                     # NFR-U0-SEC-02 lint (pre-commit)
│   ├── validate_registry.py               # YAML schema check, sha256 fixity
│   └── validate_release.py                # shape diff for NFR-U0-EVO-03
├── shared_contracts/                      # the package
│   ├── __init__.py                        # curated public re-exports
│   │
│   ├── jobs/                              # CP-Queue
│   │   ├── __init__.py
│   │   ├── extraction_job.py
│   │   └── meal_plan_job.py
│   │
│   ├── callbacks/                         # CP-Callback
│   │   ├── __init__.py
│   │   ├── extraction_result.py
│   │   └── meal_plan_result.py            # wraps MealPlanPayload from value_objects/
│   │
│   ├── public/                            # CP-Public REST DTOs
│   │   ├── __init__.py
│   │   ├── recipe.py                      # RecipeSummary, RecipeDetail, Ingredient
│   │   └── meal_plan.py                   # MealPlan (public read shape; composed from value_objects)
│   │
│   ├── value_objects/                     # IP-Internal, boundary-neutral
│   │   ├── __init__.py                    # plain BaseModel, no boundary base class
│   │   ├── meal_plan_day.py               # MealPlanDay, MealSlot
│   │   ├── shopping_list.py               # ShoppingList, ShoppingListItem
│   │   ├── meal_plan_payload.py           # MealPlanPayload — composes the above; used by callbacks/meal_plan_result.py
│   │   ├── ingredient.py                  # Ingredient (used by both public/recipe and partial-extracted)
│   │   ├── label_entry.py                 # LabelEntry value object
│   │   └── confidence.py                  # ConfidenceReport, ConfidenceLevel
│   │
│   ├── registry/                          # LabelRegistry + RegistrySnapshot
│   │   ├── __init__.py
│   │   ├── snapshot.py
│   │   ├── loader.py
│   │   └── data/                          # YAML files (checked in)
│   │       ├── meal_type.yaml
│   │       ├── cuisine.yaml
│   │       └── ...
│   │
│   ├── errors/                            # exception hierarchy + ErrorCode
│   │   ├── __init__.py
│   │   ├── codes.py                       # ErrorCode StrEnum
│   │   ├── base.py                        # U0Error, intermediate categories
│   │   ├── schema.py                      # SchemaError subclasses
│   │   ├── registry.py                    # RegistryError subclasses
│   │   ├── validation.py                  # ContractValidationError
│   │   └── response.py                    # ErrorResponse model
│   │
│   ├── parse.py                           # parse_json[T] (DP-U0-PERF-01)
│   ├── logging.py                         # correlation_fields, error_context
│   │
│   ├── _internal/                         # not part of the public API
│   │   ├── __init__.py
│   │   ├── base_models.py                 # CrossProcessModel, PublicAPIModel, mixin
│   │   ├── boundary.py                    # BoundaryKind StrEnum
│   │   ├── patterns.py                    # BoundedPattern + every regex used in U0
│   │   ├── caps.py                        # field caps + MAX_PAYLOAD_BYTES
│   │   └── version.py                     # VersionEnvelope + compatibility logic
│   │
│   └── testing/                           # extras-only
│       ├── __init__.py
│       └── strategies.py                  # Hypothesis strategies (DP-U0-TEST-01)
│
└── tests/
    ├── unit/
    │   ├── test_field_caps.py
    │   ├── test_registry_complexity.py    # MEM-03 build-breaking
    │   ├── test_registry_loader.py        # SEC-03 sha256 fixity
    │   ├── test_typed_exceptions.py       # OBS-01
    │   ├── test_correlation_fields.py     # OBS-02
    │   ├── test_error_response_schema.py  # ErrorCode enum in JSON Schema
    │   └── test_pyproject_runtime_deps.py # MAINT-03 allowlist
    ├── property/
    │   ├── test_pbt_01_to_11.py
    │   ├── test_pbt_12_boundary_leak.py   # iterates BaseModel.__subclasses__()
    │   └── test_pbt_13_fast_path.py       # round-trip via parse_json
    └── perf/
        ├── test_validation_latency.py     # PERF-01 (mean+2σ gate)
        ├── test_validation_linearity.py   # PERF-02
        ├── test_registry_memory.py        # MEM-01..02
        └── test_registry_lookup_perf.py   # MEM-03 advisory benchmark
```

### Public surface rule

Consumers import only from `shared_contracts` (the package root) or `shared_contracts.testing` (extras). Sub-package imports (e.g., `from shared_contracts.jobs.extraction_job import ExtractionJob`) work but are not part of the SemVer surface — internal layout is reserved for refactoring under any minor bump.

### Boundary classification of `value_objects/`

`value_objects/` hosts the IP-Internal value-object types that need to compose into **both** CP-Callback payloads (e.g., `MealPlanResult` wrapping `MealPlanPayload` wrapping `MealPlanDay[]`) **and** CP-Public response payloads (e.g., `MealPlan` wrapping `MealPlanDay[]`). They are deliberately:

- **Plain `BaseModel` subclasses** — they do NOT inherit from `CrossProcessModel` (would force snake_case wire) or `PublicAPIModel` (would force camelCase aliasing). The boundary's serialisation rules apply at the *outermost* model only.
- **Boundary-neutral** in `_BOUNDARY` semantics — they're embedded into models on either boundary; the host model determines whether the eventual JSON is camelCase or snake_case.
- **Importable from the public surface** — `MealPlan` (CP-Public) embeds `MealPlanDay`, so consumers using the public DTO must be able to construct/inspect `MealPlanDay` instances.

This was previously caught at U0 Functional Design (revision applied 2026-05-03 to fix the "CP-Public DTO embedded inside a CP-Callback" mixed-style bug) and is now reflected in the package layout. PBT-12 verifies that camelCase aliasing only fires at the outermost CP-Public boundary, never via `MealPlanDay` etc. on a callback wire.

---

## 2. Logical Components

### LC-U0-01 — Boundary Base Classes

**Module**: `shared_contracts/_internal/base_models.py`
**Pattern**: DP-U0-CFG-01

| Class | Boundary | Notes |
|---|---|---|
| `BoundaryKind` (StrEnum) | — | `CP_QUEUE`, `CP_CALLBACK`, `CP_PUBLIC`, `IP_INTERNAL` |
| `CrossProcessModel(BaseModel)` | CP-Queue, CP-Callback | `extra=forbid`, `frozen=True`, no aliases, snake_case wire |
| `PublicAPIModel(BaseModel)` | CP-Public | `extra=forbid`, `populate_by_name=True`, camelCase aliases |
| `CorrelatableMixin` | — | Adds `.correlation_fields()` to cross-process models that carry correlation_id |

**Subclass discipline**: every concrete model sets `_BOUNDARY: ClassVar[BoundaryKind]`. PBT-12 walks subclasses and asserts boundary-appropriate serialisation.

---

### LC-U0-02 — LabelRegistry

**Modules**: `shared_contracts/registry/snapshot.py`, `shared_contracts/registry/loader.py`
**Pattern**: DP-U0-REG-01

| Class / Object | Role |
|---|---|
| `RegistrySnapshot` (frozen dataclass) | One immutable per-(dimension, version) record: `active`, `deprecated`, `deprecation_reasons`, `replacement_for`, `sha256` |
| `LabelRegistry` (frozen dataclass) | Read-only API: `is_known`, `is_deprecated`, `replacement_for`, `active_version` |
| `REGISTRY` (module-level) | The single eager-loaded `LabelRegistry` instance |
| `_load_at_import()` (private) | Walks `registry/data/*.yaml`, parses with `yaml.safe_load`, computes sha256, freezes into snapshots |

**Lifecycle**: load triggered by importing `shared_contracts` (or any sub-package that transitively imports `registry`). Failure raises at import time. Process never reloads — BR-REG-01.

---

### LC-U0-03 — Exception Hierarchy

**Modules**: `shared_contracts/errors/`
**Pattern**: DP-U0-ERR-01

| Class | Parents | Concrete fields | Code |
|---|---|---|---|
| `U0Error` | `Exception` | `code: ErrorCode` | — (abstract) |
| `SchemaError` | `U0Error` | — | — (intermediate) |
| `SchemaVersionMismatchError` | `SchemaError` | `expected_major: int`, `received_major: int`, `model_name: str` | `SCHEMA_VERSION_MISMATCH` |
| `SchemaEnvelopeMissingError` | `SchemaError` | `model_name: str` | `SCHEMA_ENVELOPE_MISSING` |
| `SchemaCompatibilityError` | `SchemaError` | `expected: str`, `received: str`, `kind: Literal["minor","patch"]` | `SCHEMA_COMPATIBILITY` |
| `RegistryError` | `U0Error` | — | — (intermediate) |
| `UnknownLabelError` | `RegistryError` | `dimension: str`, `value: str`, `version: str` | `UNKNOWN_LABEL` |
| `DeprecatedLabelEmittedError` | `RegistryError` | `dimension: str`, `value: str`, `replacement: str \| None` | `DEPRECATED_LABEL_EMITTED` |
| `UnknownRegistryVersionError` | `RegistryError` | `dimension: str`, `version: str` | `UNKNOWN_REGISTRY_VERSION` |
| `ContractValidationError` | `U0Error` | `errors: list[ValidationErrorDetail]` | `CONTRACT_VALIDATION` |

Each concrete class implements `_extra_log_fields()` to reflect its typed attributes for `error_context`.

---

### LC-U0-04 — ErrorCode + ErrorResponse

**Modules**: `shared_contracts/errors/codes.py`, `shared_contracts/errors/response.py`
**Pattern**: DP-U0-ERR-02

| Symbol | Kind | Notes |
|---|---|---|
| `ErrorCode` | `StrEnum` | Single source of truth for all error codes; iterated by consumers; used as `ErrorResponse.code` field type |
| `ErrorResponse` | `PublicAPIModel` | `code: ErrorCode`, `message: str`, `request_id: str` (echoed from `X-Request-ID`), `details: dict \| None` (job-related failures put `correlation_id` here) |

JSON Schema for `ErrorResponse` includes `enum: [...]` for `code` automatically — verified by `tests/unit/test_error_response_schema.py`.

---

### LC-U0-05 — BoundedPattern Inventory

**Module**: `shared_contracts/_internal/patterns.py`
**Pattern**: DP-U0-SEC-01

| Constant | Pattern | `max_length` | Used by |
|---|---|---|---|
| `KEBAB_CASE` | `^[a-z][a-z0-9-]*[a-z0-9]$` (anchored) | 64 | label values, dimension names |
| `SEMVER` | `^\d+\.\d+\.\d+$` | 32 | `VersionEnvelope.schema_version` |
| `LABEL_VALUE` | `^[a-z][a-z0-9-]*$` | 64 | `LabelEntry.value` |
| `URL_HTTPS` | `^https://[a-z0-9.-]+(/[A-Za-z0-9._~:/?#\[\]@!$&'()*+,;=%-]*)?$` | 2048 | `RecipeDetail.source_url` |

Every entry constructed via `BoundedPattern(re.compile(...), max_length=...)`. The `tools/check_regex.py` lint walks this module only.

---

### LC-U0-06 — Caps Constants

**Module**: `shared_contracts/_internal/caps.py`
**Re-exported from**: `shared_contracts/__init__.py` (only `MAX_PAYLOAD_BYTES`)
**Pattern**: DP-U0-SEC-02

| Constant | Value | Driven by | Public? |
|---|---|---|---|
| `MAX_PAYLOAD_BYTES` | `1_048_576` | NFR-U0-SEC-01 cross-mirror with U1 | **Yes** |
| `IDENTIFIER_MAX` | `64` | BR-VO-02 | No |
| `TITLE_MAX` | `256` | BR-REC-01 | No |
| `INSTRUCTION_STEP_MAX` | `2_000` | BR-REC-02 | No |
| `INSTRUCTION_LIST_MAX` | `200` | BR-REC-02 | No |
| `INGREDIENT_LIST_MAX` | `100` | BR-REC-03 | No |
| `SHOPPING_LIST_MAX` | `500` | BR-MEAL-04 | No |

---

### LC-U0-07 — Logging Helpers

**Module**: `shared_contracts/logging.py`
**Pattern**: DP-U0-OBS-01, DP-U0-OBS-02

| Symbol | Form | Returns |
|---|---|---|
| `correlation_fields(model)` | free function | `{correlation_id, job_id, model_name, schema_version}` |
| `CorrelatableMixin.correlation_fields()` | method | (delegates to free function) |
| `error_context(exc)` | free function | `{error_code, error_type, **exc._extra_log_fields()}` |
| `U0Error.to_log_fields()` | method | (delegates to free function) |

---

### LC-U0-08 — Fast-Path JSON Parser

**Module**: `shared_contracts/parse.py`
**Pattern**: DP-U0-PERF-01

| Symbol | Signature |
|---|---|
| `parse_json[T: BaseModel](raw: bytes \| str, cls: type[T]) -> T` | calls `cls.model_validate_json(raw)`; on `pydantic.ValidationError` raises `ContractValidationError.from_pydantic(exc, cls=cls)` |
| `ContractValidationError.from_pydantic` | classmethod; pulls per-error structured detail out of Pydantic's error list |

PBT-13 (round-trip via `parse_json`) lives in `tests/property/test_pbt_13_fast_path.py`.

---

### LC-U0-09 — Test Strategies (extras)

**Module**: `shared_contracts/testing/strategies.py`
**Distribution**: `[project.optional-dependencies.testing]` — install via `pip install shared_contracts[testing]`
**Pattern**: DP-U0-TEST-01

Strategies exposed:
- Primitives: `correlation_id_strategy`, `kebab_case_strategy`, `semver_strategy`, `iso_datetime_strategy`
- Value objects: `label_entry_strategy(dimension, version)`, `version_envelope_strategy`, `ingredient_strategy`
- Cross-process payloads: `extraction_job_strategy`, `extraction_result_strategy`, `meal_plan_job_strategy`, `meal_plan_result_strategy`, `meal_plan_payload_strategy`
- Public DTOs: `recipe_detail_strategy`, `meal_plan_strategy`

Used by U0's own PBT suite; published for U1/U2/U3 to import.

---

### LC-U0-10 — Release Tooling

**Module**: `tools/`
**Pattern**: DP-U0-EVO-01

| Tool | Purpose | Stage |
|---|---|---|
| `tools/check_regex.py` | AST-walk `_internal/patterns.py`; assert anchored, no nested quantifiers | pre-commit + `fast` CI |
| `tools/validate_registry.py` | YAML schema validate; recompute and assert sha256 | `fast` CI |
| `tools/validate_release.py` | Shape diff against previous tag; emit machine-readable BR-rule diff | `release.yml` |
| `tools/release.sh` | Reads `validate_release.py` output; auto-templates migration guide; runs section-completeness check; writes CHANGELOG.md entry | `release.yml` |

---

## 3. Public API Surface

`shared_contracts/__init__.py` curates the re-exports. Anything not listed is internal.

```python
# Models (CP-Queue)
from shared_contracts.jobs import ExtractionJob, MealPlanJob

# Models (CP-Callback)
from shared_contracts.callbacks import ExtractionResult, MealPlanResult

# Models (CP-Public)
from shared_contracts.public import RecipeSummary, RecipeDetail, MealPlan

# Value objects (IP-Internal, boundary-neutral; composed into both callback and public DTOs)
from shared_contracts.value_objects import (
    MealPlanDay, MealSlot,
    ShoppingList, ShoppingListItem,
    MealPlanPayload,
    Ingredient,
    LabelEntry,
    ConfidenceReport, ConfidenceLevel,
)

# Errors
from shared_contracts.errors import (
    ErrorCode, ErrorResponse,
    U0Error, SchemaError, RegistryError, ContractValidationError,
    SchemaVersionMismatchError, SchemaEnvelopeMissingError, SchemaCompatibilityError,
    UnknownLabelError, DeprecatedLabelEmittedError, UnknownRegistryVersionError,
)

# Parsing & logging
from shared_contracts.parse import parse_json
from shared_contracts.logging import correlation_fields, error_context

# Registry (read-only API)
from shared_contracts.registry import REGISTRY, LabelRegistry, RegistrySnapshot

# Caps (only the boundary-relevant one)
from shared_contracts._internal.caps import MAX_PAYLOAD_BYTES

# Boundary marker (so consumers can introspect)
from shared_contracts._internal.boundary import BoundaryKind
```

---

## 4. Component-to-Pattern Map

| Component | Pattern(s) |
|---|---|
| LC-U0-01 (base classes) | DP-U0-CFG-01 |
| LC-U0-02 (registry) | DP-U0-REG-01 |
| LC-U0-03 (exceptions) | DP-U0-ERR-01 |
| LC-U0-04 (`ErrorCode` / `ErrorResponse`) | DP-U0-ERR-02 |
| LC-U0-05 (patterns) | DP-U0-SEC-01 |
| LC-U0-06 (caps) | DP-U0-SEC-02 |
| LC-U0-07 (logging helpers) | DP-U0-OBS-01, DP-U0-OBS-02 |
| LC-U0-08 (`parse_json`) | DP-U0-PERF-01 |
| LC-U0-09 (test strategies) | DP-U0-TEST-01 |
| LC-U0-10 (release tooling) | DP-U0-EVO-01 |

Every pattern is hosted by a named component; every component cites at least one pattern. Components without an associated NFR (e.g., a future `recipes/` sub-package adding a new public DTO) are acceptable; the converse — a pattern without a host component — is a defect.

---

## 5. Cross-Unit Touchpoints (mirror in `domain-entities.md` Section 12)

These are obligations U0 imposes on consumers that this stage created. They will be appended to U0 functional design's `domain-entities.md` Section 12 in the next edit.

| # | U0 Component / Constant | Consumer obligation |
|---|---|---|
| X-NFRD-01 | `shared_contracts.MAX_PAYLOAD_BYTES` | U1 FastAPI body-size middleware MUST read this constant; no local override |
| X-NFRD-02 | U0 errors deliberately do **not** inherit from `pydantic.ValidationError` | U1's `RequestValidationError` handler MUST translate Pydantic's `ValidationError` into the shared `ErrorResponse` independently |
| X-NFRD-03 | `shared_contracts.parse.parse_json` | U1 / U2 / U3 SHOULD use this helper for cross-process JSON inputs. PBT-13 (correctness) and the PERF-01 benchmark (timing) both exercise this path inside U0; consumers gain the same correctness/timing guarantees only when they go through `parse_json`. |
| X-NFRD-04 | `shared_contracts.testing.strategies` | U1 / U2 / U3 SHOULD import strategies from here rather than rolling their own |
| X-NFRD-05 | Typed-exception metric obligation (already present from NFR Requirements) | U1 / U2 / U3 each emit a counter `<unit>_u0_<exc_name>_total` for every U0 typed exception they catch |
