# U0 Shared Contracts — Domain Entities

This document defines every entity, DTO, job payload, enum, and value object exposed by the U0 `shared_contracts` Python package. It is the single source of truth for **what data shapes exist**; `business-rules.md` covers **what's true about them** and `business-logic-model.md` covers **how they flow**.

All models target **Pydantic v2** (Q10:A). Field types use Python 3.11+ syntax (`X | None`, `list[X]`).

---

## 1. Boundary Classification (anchor for the rest of the document)

Every model in U0 belongs to exactly one boundary class. The class determines its `model_config` (validation strictness regime) and whether it carries a `schema_version` field.

| Class | Description | Carries `schema_version`? | `extra` | Strictness regime | `alias_generator` |
|---|---|---|---|---|---|
| **CP-Job** | Queue job payloads (Redis: backend → worker) | Yes | `"forbid"` | Selective per-field `Strict` (see below) | none |
| **CP-Callback** | Worker → U1 `/internal/*` HTTP callback DTOs | Yes | `"forbid"` | Selective per-field `Strict` | none |
| **CP-Public** | Angular ↔ U1 public REST DTOs | Yes (in `meta` envelope, not the model itself) | `"forbid"` | Selective per-field `Strict` | `to_camel` |
| **IP-Internal** | DTOs handed within a single FastAPI process | No | `"ignore"` | Default coercion | none |
| **VO** | Value objects embedded inside other models | inherits from parent | inherits | inherits (selective `Strict` is per-field, so each VO declares its own) | inherits |
| **Enum** | Closed-set categorical types | n/a | n/a | n/a | n/a |
| **RegistryEntry** | A label drawn from a versioned `LabelRegistry` | n/a | n/a | n/a | n/a |

### Strictness regime: selective per-field `Strict`, not global `strict=True`

The earlier draft set `strict=True` on the cross-process base classes. That has been changed because Pydantic v2's global `strict=True` interacts poorly with normal JSON shapes — for example, an integer arriving as `"42"` from a JS client would be rejected even though the producer wasn't trying to do anything wrong. Pydantic v2's JSON validator already handles `UUID`, `datetime`, and `Enum` correctly when fed strings inside `model_validate_json(...)`, so the things we genuinely want to keep strict are the *primitive numeric and bool fields* where coercion masks a real bug.

**The rule**:
- `extra="forbid"` is **global** on every cross-process model. This is the part that detects drift (unknown fields are always rejected).
- Strictness is **per-field**, applied via `Annotated[T, Strict()]` (or `pydantic.types.StrictInt`/`StrictFloat`/`StrictBool`) **only where coercion would mask a producer bug**.

**Where we apply per-field `Strict`** (non-exhaustive examples; concrete decisions baked into each model):
- Integers carrying counts or budgets (`attempt`, `target_days`, `servings_per_meal`, `cook_time_minutes`, `prep_time_minutes`, `duration_ms`).
- Floats representing probabilities (`overall_confidence`, every `field_confidence` value).
- `bool` fields (none currently, but the rule is fixed).

**Where we deliberately allow JSON-string coercion**:
- `UUID`, `datetime`, `Enum`, and `Literal` fields — Pydantic v2's JSON validator handles the canonical representations natively and rejecting them would cause real-world client breakage for no diagnostic value.

A unit test (PBT-11) confirms the chosen `Strict` set: every cross-process model's primitive numeric and bool fields are wrapped in `Strict`. This catches drift if a future field is added without the wrapper.

Three base classes in `shared_contracts/base.py` express the cross-process configs (`CrossProcessJobModel`, `CrossProcessCallbackModel`, `PublicAPIModel`) — they set `extra="forbid"` and the alias generator only. All other models inherit from one of these or from a plain `BaseModel` for IP-Internal.

---

## 2. Enums (closed sets)

Per Q5:E, enums are reserved for dimensions whose label set is genuinely closed. Evolving label sets (cuisine, course, dietary tags, season) live in `LabelRegistry` instead — see Section 4.

### `ProcessingStatus`
States of an extraction job's lifecycle.

| Value | Meaning |
|---|---|
| `PENDING` | Job enqueued, not yet picked up |
| `IN_PROGRESS` | Worker has consumed the job |
| `AWAITING_REVIEW` | Extraction completed; admin has not yet approved |
| `APPROVED` | Admin approved; recipe is searchable and embedding indexed |
| `REJECTED` | Admin rejected; recipe is hidden |
| `FAILED` | Worker reported a terminal error (after retry budget) |

### `ReviewStatus`
Sub-state used during admin review (orthogonal to `ProcessingStatus.AWAITING_REVIEW`).

| Value | Meaning |
|---|---|
| `UNREVIEWED` | No admin has opened it |
| `IN_REVIEW` | Admin has the record open (advisory; not a lock) |
| `EDITED` | Admin made changes but has not yet approved |
| `APPROVED` | Admin approved (mirrors `ProcessingStatus.APPROVED`) |
| `REJECTED` | Admin rejected |

### `MealPlanType`
Which family of meal plans a request belongs to.

| Value | Meaning |
|---|---|
| `WEEKDAY_DINNERS` | Mon–Fri evening meals |
| `FULL_WEEK` | Seven days, all main meals |
| `BATCH_COOK` | Plans optimised for cook-once-eat-many-times |
| `OCCASION` | Single special-occasion menu (e.g., Sunday roast) |

### `UserRole`
| Value | Meaning |
|---|---|
| `ADMIN` | Catherine — write access to recipes, may trigger reprocessing |
| `VIEWER` | Aoife — read-only |

### `ConfidenceLevel`
Coarse bucketing of `overall_confidence` for UI sorting and review priority. Computed, not stored.

| Value | Range |
|---|---|
| `HIGH` | `>= 0.85` |
| `MEDIUM` | `>= 0.60` and `< 0.85` |
| `LOW` | `< 0.60` |

### `ErrorCode`
Machine-readable error codes used by `ErrorResponse` (Q8:E). Closed set. Adding a code is a U0 release.

| Value | HTTP status |
|---|---|
| `VALIDATION_ERROR` | 422 |
| `SCHEMA_VERSION_MISMATCH` | 409 |
| `IDEMPOTENCY_CONFLICT` | 409 |
| `NOT_FOUND` | 404 |
| `UNAUTHORIZED` | 401 |
| `FORBIDDEN` | 403 |
| `INTERNAL_ERROR` | 500 |
| `UPSTREAM_TIMEOUT` | 504 |

---

## 3. Value Objects

Value objects are embedded inside other models. They have no identity of their own.

### `Ingredient` (Q9:B — structured + raw preserved)
```python
class Ingredient(BaseModel):
    name: str                      # e.g., "flour"
    quantity: float | None         # e.g., 200.0; None when illegible
    unit: str | None               # e.g., "g"; None when bare ("2 onions")
    raw: str                       # the verbatim line, always preserved
```
- `name` MUST be non-empty after `.strip()`.
- `raw` MUST be non-empty after `.strip()`.
- See `business-rules.md` BR-VO-01 for normalisation rules.

### `LabelEntry`
A label drawn from a registry, carrying provenance.
```python
class LabelEntry(BaseModel):
    dimension: str                 # e.g., "cuisine", "dietary"
    value: str                     # e.g., "italian"
    registry_version: str          # e.g., "1.4.0"
```
Validated against the in-process `LabelRegistry` (Section 4).

### `ConfidenceReport` (Q4:D)
```python
class ConfidenceReport(BaseModel):
    overall_confidence: float                   # 0.0–1.0, calibrated
    field_confidence: dict[str, float]          # per-field scores
    extraction_method: dict[str, ExtractionMethod]  # per-field provenance
    calibrator_version: str                     # versioned model used to compute overall
```

### `ExtractionMethod` (enum used inside `ConfidenceReport`)
| Value | Meaning |
|---|---|
| `OCR_HIGH_CONFIDENCE` | Tesseract returned high-confidence chars |
| `OCR_LOW_CONFIDENCE` | Tesseract returned low-confidence chars |
| `LLM_EXTRACTED` | Field came from the extraction LLM |
| `CLASSIFIER_PREDICTED` | Field is a classifier label |
| `ADMIN_EDITED` | Field was overridden by admin during review |
| `MISSING` | Could not be extracted |

---

## 4. Label Registry (Q5:E)

The label registry is part of U0. It validates the open-vocabulary classifier dimensions at runtime without making every label change a schema release.

### Files
```
shared_contracts/registries/
├── cuisine.yaml
├── course.yaml
├── dietary.yaml
├── season.yaml
└── _registry_index.yaml      # tracks active version per dimension
```

### `RegistryEntry` (the YAML row shape)
```yaml
- value: "italian"
  introduced_in: "1.0.0"
  deprecated_in: null
  display_name: "Italian"
- value: "italian-northern"
  introduced_in: "1.4.0"
  deprecated_in: null
  display_name: "Northern Italian"
```

### `LabelRegistry` (in-Python value object)
```python
class LabelRegistry(BaseModel):
    dimension: str
    version: str                   # SemVer
    entries: list[RegistryEntryModel]

class RegistryEntryModel(BaseModel):
    value: str                     # canonical, kebab-case, ASCII
    introduced_in: str             # SemVer
    deprecated_in: str | None
    display_name: str
```
Loaded once per worker/process startup, cached in memory. Pydantic field validators on classifier-emitted fields look up `value` in the active registry. Deprecated entries remain valid (so old recipes still validate) but the classifier MUST NOT emit new ones — see BR-REG-03.

---

## 5. Versioning Envelope (Q1:E)

All cross-process models inherit a versioning envelope.

```python
class VersionedModel(BaseModel):
    schema_version: Literal["1.0"] = "1.0"   # bump when shape changes
```

`CrossProcessJobModel` and `CrossProcessCallbackModel` extend `VersionedModel`. `PublicAPIModel` carries version inside a `meta` field per public-API style (`meta.schema_version`).

### What major / minor / patch actually mean here

`extra="forbid"` (BR-BASE-01) intentionally limits what cross-version compatibility can mean. There is no "old consumer accepts new optional field" path — the older consumer has not heard of the new field and will reject the payload outright. So the version axis collapses, and we adopt the following deliberate convention:

| Bump | Meaning | Forward-compatible across deploys? |
|---|---|---|
| **Major** (`1.x → 2.0`) | Any change to the shape of the model: adding a field, removing a field, renaming, retyping, narrowing constraints in a way that rejects previously-valid values, changing required/optional. | **No.** Producers and consumers must be coordinated. |
| **Minor** (`1.0 → 1.1`) | Constraint *relaxations* that broaden what's accepted (e.g., increasing a `max_length`, adding an enum value with no semantic shift in old values), changes to descriptions/docs/examples. **No new fields, no removed fields, no renames.** | Yes — old consumer still accepts new payloads, new consumer still accepts old payloads. |
| **Patch** (`1.1.0 → 1.1.1`) | Documentation, examples, JSON Schema metadata, internal refactors that don't touch the JSON shape. | Yes. |

This is more conservative than typical SemVer, and it is correct for a strict-extras contract. A field addition that "feels minor" really is a major bump under this regime, because old consumers will reject it. Calling it minor would create the exact silent-breakage class of bug Q1:E was introduced to prevent.

**Practical guidance**:
- If you find yourself wanting to bump minor in order to add a field, you actually want a major bump.
- If a field really does need to be "soft-added" (rolled out without coordinated deploys), the right pattern is a new top-level model name with a new path (e.g., `ExtractionJobV2` on a different queue), not a minor bump on the existing one.

Consumers reject mismatched majors at the validator level (BR-BASE-03). Minors and patches pass through unchanged.

---

## 6. Queue Job Payloads (CP-Job)

### `ExtractionJob`
Backend → extraction-worker via Redis `extraction` queue.

```python
class ExtractionJob(CrossProcessJobModel):
    job_id: UUID                   # primary key for this job
    idempotency_key: UUID          # = job_id by convention; see BR-JOB-04
    recipe_id: UUID                # the in-progress Recipe row
    scan_paths: list[str]          # storage paths to one or more scan images
    requested_by_user_id: UUID
    requested_at: datetime         # UTC, tz-aware
    attempt: int                   # 1-based; incremented on retry
    correlation_id: UUID           # for log tracing
```
- `attempt >= 1`
- `len(scan_paths) >= 1`

### `MealPlanJob`
Backend → meal-plan-worker via Redis `meal_plan` queue.

```python
class MealPlanJob(CrossProcessJobModel):
    job_id: UUID
    idempotency_key: UUID
    plan_id: UUID                  # the in-progress MealPlan row
    request: PlanRequest           # see Section 7
    requested_by_user_id: UUID
    requested_at: datetime
    attempt: int
    correlation_id: UUID
```

---

## 7. Public REST DTOs (CP-Public)

These models use `alias_generator=to_camel` (Q7:C). Internally, fields are `snake_case`; on the wire, they are `camelCase`.

### `PlanRequest`
```python
class PlanRequest(PublicAPIModel):
    plan_type: MealPlanType
    target_days: int                          # 1..14
    servings_per_meal: int                    # 1..12
    dietary_filters: list[LabelEntry]         # validated against dietary registry
    cuisine_preferences: list[LabelEntry]     # validated against cuisine registry
    exclude_recipe_ids: list[UUID]            # admin-supplied excludes
    notes: str | None                         # free-form
```

### `RecipeSummary`
List/grid view shape.
```python
class RecipeSummary(PublicAPIModel):
    recipe_id: UUID
    title: str
    cover_image_path: str | None
    cuisine: list[LabelEntry]
    course: list[LabelEntry]
    dietary: list[LabelEntry]
    season: list[LabelEntry]
    overall_confidence: float
    confidence_level: ConfidenceLevel
    processing_status: ProcessingStatus
```

### `RecipeDetail`
Full recipe shape used on the detail page and during admin review of approved records.
```python
class RecipeDetail(PublicAPIModel):
    recipe_id: UUID
    title: str
    description: str | None
    ingredients: list[Ingredient]
    instructions: list[str]                   # ordered steps
    cuisine: list[LabelEntry]
    course: list[LabelEntry]
    dietary: list[LabelEntry]
    season: list[LabelEntry]
    servings: int | None
    cook_time_minutes: int | None
    prep_time_minutes: int | None
    overall_confidence: float
    processing_status: ProcessingStatus
    review_status: ReviewStatus
    scan_image_paths: list[str]               # readable by frontend via signed URL
    created_at: datetime
    updated_at: datetime
```

### Meal-plan composition: shared building blocks vs boundary wrappers

The structural pieces of a meal plan (`MealPlanDay`, `MealSlot`, `ShoppingList`, `ShoppingListItem`) are **plain BaseModel value objects** — they are NOT classified CP-Public, because they need to compose into both a CP-Public response shape (`MealPlan`) and a CP-Callback payload shape (`MealPlanPayload`) without inheriting boundary-specific styling (camelCase aliases, public envelope assumptions). This avoids the "CP-Public DTO embedded inside a CP-Callback" mixed-style bug.

```python
# IP-Internal value objects — composable into either boundary
class MealPlanDay(BaseModel):
    day_index: StrictInt                      # 0-based
    meals: list[MealSlot]

class MealSlot(BaseModel):
    slot: str                                 # e.g., "dinner", "lunch"
    recipe_id: UUID                           # MUST exist in candidate set
    servings: StrictInt
    notes: str | None = None

class ShoppingList(BaseModel):
    items: list[ShoppingListItem]
    generated_at: datetime

class ShoppingListItem(BaseModel):
    name: str                                 # canonicalised
    quantity: float | None                    # aggregated; None if unaggregable
    unit: str | None                          # canonical unit per BR-VO-01
    source_recipe_ids: list[UUID]             # provenance trail
    raw_lines: list[str]                      # original ingredient strings
```

### `MealPlan` (CP-Public — frontend response shape)
```python
class MealPlan(PublicAPIModel):
    plan_id: UUID
    request: PlanRequest
    days: list[MealPlanDay]
    shopping_list: ShoppingList
    generated_at: datetime
    plan_llm_version: str
```
The wrapper carries the `PublicAPIModel` config (`extra="forbid"`, `alias_generator=to_camel`); the embedded value objects carry only their plain shape. When the public response is serialised, `to_camel` is applied at the wrapper level — Pydantic v2's `populate_by_name` propagation gives consistent camelCase for all nested fields without forcing the value objects themselves to declare `PublicAPIModel`.

### `MealPlanPayload` (CP-Callback — worker → U1 inner DTO)
The shape U3 actually puts on the wire when calling `/internal/meal-plans/{id}/result`.
```python
class MealPlanPayload(BaseModel):           # plain BaseModel — composed inside MealPlanResult
    plan_id: UUID
    request: PlanRequest                    # see note below
    days: list[MealPlanDay]
    shopping_list: ShoppingList
    generated_at: datetime
    plan_llm_version: str
```
Note on `PlanRequest`: the worker echoes the request it was given. `PlanRequest` is itself classified CP-Public, but inside a CP-Callback its camelCase aliasing does not fire — the worker writes JSON via `model_dump()` (Python-side names, snake_case) on its own `MealPlanResult` model, not via the public alias path. PBT-12 round-trips this to confirm no aliasing leaks across boundaries.

---

## 8. Worker Callback DTOs (CP-Callback)

These models use the strict cross-process config; **no** camelCase aliasing (workers are Python ↔ Python).

### `ExtractionResult`
Worker → `POST /internal/recipes/{recipe_id}/extraction-result`.
```python
class ExtractionResult(CrossProcessCallbackModel):
    job_id: UUID
    idempotency_key: UUID
    recipe_id: UUID
    extracted: PartialExtractedRecipe        # see Section 9
    confidence: ConfidenceReport
    classifier_version: str
    extraction_llm_version: str
    completed_at: datetime
    duration_ms: Annotated[int, Strict()]
```

### `MealPlanResult`
Worker → `POST /internal/meal-plans/{plan_id}/result`. Wraps the boundary-neutral `MealPlanPayload` (Section 7) — never the public `MealPlan`.
```python
class MealPlanResult(CrossProcessCallbackModel):
    job_id: UUID
    idempotency_key: UUID
    plan_id: UUID
    plan: MealPlanPayload                    # IP-Internal payload; NOT the CP-Public MealPlan
    candidate_recipe_ids: list[UUID]         # set the planner chose from
    plan_llm_version: str
    rag_retriever_version: str
    completed_at: datetime
    duration_ms: Annotated[int, Strict()]
```
U1 receives `MealPlanResult`, persists, and constructs the public `MealPlan` from the `MealPlanPayload` plus persistence metadata when the frontend later requests the plan. The two shapes never share a class.

### `JobFailure`
Either worker can emit this when the retry budget is exhausted.
```python
class JobFailure(CrossProcessCallbackModel):
    job_id: UUID
    idempotency_key: UUID
    target_id: UUID                          # recipe_id or plan_id
    error_code: ErrorCode
    error_message: str
    failed_at: datetime
    attempts: int
```

---

## 9. Partial vs Validated Recipes (Q3:C)

Two distinct types reflect the review-workflow lifecycle.

### `PartialExtractedRecipe` (during review only)
Everything optional; this is what the worker emits and what the admin edits.
```python
class PartialExtractedRecipe(BaseModel):              # IP-Internal
    title: str | None
    description: str | None
    ingredients: list[Ingredient] | None
    instructions: list[str] | None
    cuisine: list[LabelEntry] | None
    course: list[LabelEntry] | None
    dietary: list[LabelEntry] | None
    season: list[LabelEntry] | None
    servings: int | None
    cook_time_minutes: int | None
    prep_time_minutes: int | None
```

### `Recipe` (validated, post-approval)
A `Recipe` is what U1 persists once an admin approves a `PartialExtractedRecipe`. Required fields are enforced by Pydantic at construction time, so a `Recipe` cannot exist in an invalid state.
```python
class Recipe(BaseModel):                              # IP-Internal
    recipe_id: UUID
    title: str                                        # required, non-empty
    description: str | None
    ingredients: list[Ingredient]                     # len >= 1
    instructions: list[str]                           # len >= 1
    cuisine: list[LabelEntry]
    course: list[LabelEntry]
    dietary: list[LabelEntry]
    season: list[LabelEntry]
    servings: int | None
    cook_time_minutes: int | None
    prep_time_minutes: int | None
    created_by_user_id: UUID
    approved_by_user_id: UUID
    approved_at: datetime
    created_at: datetime
    updated_at: datetime
```
The promotion `PartialExtractedRecipe → Recipe` happens inside U1 (component C-06 Review Workflow) at admin-approval time. It is NOT something the worker can do.

---

## 10. Error Response (Q8:E)

`ErrorResponse` is the shape every error path on every U1 endpoint MUST produce. U1's stage gate (`business-rules.md` for U1) will require custom exception handlers for `RequestValidationError`, `HTTPException`, and generic `Exception` that all convert to this shape. PBT-04 enforces it in tests.

```python
class ErrorResponse(PublicAPIModel):
    code: ErrorCode
    message: str                             # human-readable, English
    details: dict[str, Any] | None           # structured context (field paths, constraint names)
    request_id: str                          # echoed from X-Request-ID header
```

---

## 11. Entity Relationship Summary (text-form ERD)

```
PartialExtractedRecipe   --(admin approves)-->   Recipe
        ^                                            |
        |                                            v
ExtractionJob ----(worker)---> ExtractionResult ---> Recipe row in U1's DB
                                                     |
                                                     v
                                                 RecipeSummary / RecipeDetail (public API)
                                                     |
                                                     v
MealPlanJob ---(worker)---> MealPlanResult ---> MealPlan { days: [MealSlot { recipe_id }], shopping_list }

LabelRegistry  ---(validates)---> LabelEntry  ---(embedded in)---> {Recipe, RecipeSummary, RecipeDetail, PlanRequest}

Every cross-process model carries schema_version (Q1:E).
Every cross-process model rejects extra fields and refuses type coercion (Q2:E).
Every error response on every endpoint conforms to ErrorResponse (Q8:E).
```

---

## 12. Rules Owned by U0 but Enforced Outside U0

Several invariants are stated authoritatively in U0's `business-rules.md` but cannot be enforced by U0 alone — they require runtime context (request handlers, log emitters, import policies) that lives in the consuming units. U0 defines the rule and provides whatever shared types or helpers the consumer needs; the **enforcement point** is a stage gate on the consumer's design and test suite.

| Rule | Stated authoritatively in U0 | Enforced in (mirror in that unit's design) |
|---|---|---|
| BR-ERR-01 — every error response is `ErrorResponse` | U0 `business-rules.md` | U1 `business-rules.md` (custom exception handlers) + U1 PBT-04 |
| BR-ERR-02 — `ErrorCode → HTTP status` mapping fixed | U0 `domain-entities.md` Section 2 | U1 PBT-05 |
| BR-ERR-03 — `request_id` always present | U0 | U1 (request-id middleware before exception handlers) |
| BR-PUB-03 — `meta.schemaVersion` envelope | U0 | U1 (response-envelope middleware) + U1 PBT-06 |
| BR-JOB-03 — `correlation_id` in every log line | U0 | U1, U2, U3 (logging adapters) |
| BR-REC-01 — `Recipe` constructed only in C-06 Review Workflow | U0 | U2, U3 stage gates (no `Recipe` import in worker code) + U1 (sole construction site) |
| BR-CB-04 — `JobFailure.error_code` MUST be terminal | U0 | U2, U3 (worker error-handling code review) |
| BR-CONF-01 — `overall_confidence` is calibrated | U0 | U2 (calibrator implementation) |
| BR-REG-03 — deprecated labels validate but cannot be emitted | U0 (validator handles validation) | U2 C-14 (post-process classifier output to drop deprecated labels) |

### Cross-unit obligations introduced at U0 NFR Design stage

These obligations were created at the U0 NFR Design stage and are recorded here for completeness (consumer units must mirror them at their own stage gates):

| ID | U0 component / constant | Consumer obligation |
|---|---|---|
| X-NFRD-01 | `shared_contracts.MAX_PAYLOAD_BYTES` (re-exported from `_internal/caps.py`) | U1's FastAPI body-size middleware MUST read this constant directly; no local copy or override. |
| X-NFRD-02 | U0 typed exceptions deliberately do **not** inherit from `pydantic.ValidationError` | U1's `RequestValidationError` handler MUST translate Pydantic's native `ValidationError` into the shared `ErrorResponse` independently of U0's exception path. |
| X-NFRD-03 | `shared_contracts.parse.parse_json[T]` | U1, U2, U3 SHOULD use this helper for cross-process JSON inputs. PBT-13 (added in U0; correctness only) round-trips every cross-process model through `parse_json`; the PERF-01 wall-clock benchmark (separate, `perf` CI) covers timing. Consumers gain both guarantees only when they go through `parse_json`. |
| X-NFRD-04 | `shared_contracts.testing.strategies` (extras) | U1, U2, U3 SHOULD import Hypothesis strategies from here rather than rolling their own, so test data tracks U0's invariants automatically. |
| X-NFRD-05 | U0 typed exception families (already present from NFR Requirements; restated for completeness) | U1, U2, U3 each emit a counter `<unit>_u0_<exc_name>_total` for every U0 typed exception they catch. |

When each consumer unit reaches its Functional Design stage, its `business-rules.md` MUST mirror the rule with the explicit cross-reference back to U0 (e.g., "BR-ERR-01 (mirror of U0 BR-ERR-01)"). This keeps the rule's authority in U0 while making the enforcement point findable in the unit that actually owns the runtime context.

---

## 13. What is NOT in U0

To keep the contracts package small and the dependency direction one-way:

- **No SQLAlchemy models.** Schema and persistence are owned by U1.
- **No HTTP clients.** Workers depend on U1's OpenAPI; clients are generated or hand-written in U1/U2/U3.
- **No business algorithms.** Confidence calibration math lives in U2; RAG retrieval lives in U3; review-workflow state machine lives in U1.
- **No infrastructure config.** Compose, Redis, Postgres, Ollama config live in U5.
- **No model artefacts or loader.** The model artefact contract and loader API live in U6.

---

## 14. Coverage Map (entities ↔ user stories ↔ FR groups)

| Entity / DTO | Stories served | FR groups |
|---|---|---|
| `ExtractionJob`, `ExtractionResult` | S-04, S-05, S-06 | FR-2 (Upload & Ingestion), FR-3 (AI Extraction) |
| `PartialExtractedRecipe`, `Recipe` | S-06, S-07 | FR-3, FR-4 (Review & Approval) |
| `RecipeSummary`, `RecipeDetail` | S-08, S-09, S-12 | FR-5 (Browse & Search) |
| `LabelEntry`, `LabelRegistry` | S-08, S-10 | FR-5, FR-6 (Categorisation) |
| `MealPlanJob`, `MealPlanResult`, `MealPlan`, `ShoppingList` | S-11, S-12, S-13 | FR-7 (Meal Planning), FR-8 (Shopping List) |
| `ErrorResponse` | All | NFR-Reliability, NFR-Observability |
| `ConfidenceReport`, `ConfidenceLevel` | S-06, S-07 | FR-3 |

All 13 stories and all FR groups have at least one entity that carries their data.
