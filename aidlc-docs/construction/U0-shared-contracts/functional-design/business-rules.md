# U0 Shared Contracts — Business Rules

U0 is a data-only package, so "business rules" here means **invariants that must hold of every instance of every model** plus **rules that govern the contracts between models**. These rules are enforced by Pydantic validators where possible, by tests (including property-based tests) where not, and by stage gates on dependent units (U1, U2, U3) where the rule transcends a single model.

Rule IDs follow `BR-<area>-<n>`:
- `BASE` — base classes, model_config, version envelope
- `JOB` — queue job payloads
- `CB` — worker callback payloads
- `REC` — recipe entities (`PartialExtractedRecipe`, `Recipe`)
- `VO` — value objects (`Ingredient`, `LabelEntry`, `ConfidenceReport`)
- `REG` — label registry
- `ERR` — error response and exception handler discipline
- `PUB` — public REST DTOs
- `CONF` — confidence semantics

Each rule states **what** must hold, **where it is enforced** (validator vs PBT vs stage gate vs documentation), and **why**.

---

## BASE — Boundary configuration discipline (Q1:E + Q2:E)

### BR-BASE-01 — Cross-process models inherit a strict, version-aware base
**What**: Every CP-Job model MUST inherit from `CrossProcessJobModel`. Every CP-Callback model MUST inherit from `CrossProcessCallbackModel`. Every CP-Public model MUST inherit from `PublicAPIModel`.
**Enforced by**: A unit test that asserts every public name in `shared_contracts` whose path contains `jobs.` / `callbacks.` / `public.` derives from the right base class. Failures break U0's CI.
**Why**: This is the mechanism that delivers Q1:E and Q2:E. If models bypass the base, strictness and versioning silently disappear.

### BR-BASE-02 — `model_config` is owned by the base classes
**What**: A subclass MUST NOT override `extra`, `frozen`, `populate_by_name`, or `alias_generator` from the base. Other config (e.g., `json_schema_extra`) is fine. Strictness is per-field (BR-BASE-05), so `strict` is NOT in `model_config` on cross-process bases.
**Enforced by**: PBT-01 — for every concrete cross-process model, `model_config["extra"]` matches the base's value.
**Why**: `extra` is the drift-detection mechanism and must be uniform; strictness is deliberately per-field so it can be applied where it catches bugs without rejecting legitimate JSON shapes.

### BR-BASE-03 — `schema_version` is `Literal[<current>]` with a default
**What**: Every cross-process model declares `schema_version: Literal["X.Y"] = "X.Y"`. Bumping `X.Y` is a release of U0.
**Enforced by**: Validator on `CrossProcessJobModel` / `CrossProcessCallbackModel` that rejects payloads whose `schema_version` major component differs from the model's pinned major.
**Why**: Independently deployed workers and backend can drift; the version field is the cheap detector.

### BR-BASE-04 — In-process models MUST NOT carry `schema_version`
**What**: `IP-Internal` models do not declare `schema_version`. Adding one is a smell that suggests the model is actually crossing a process boundary.
**Enforced by**: A unit test that asserts `IP-Internal` models have no `schema_version` field. Stage-gate review of any new model.
**Why**: Stops "version everything just in case" sprawl that defeats Q1's careful boundary classification.

### BR-BASE-05 — Strictness is per-field, not global
**What**: Cross-process models do NOT set `strict=True` in `model_config`. Strictness is applied per-field via `Annotated[T, Strict()]` (or `StrictInt` / `StrictFloat` / `StrictBool`) on:
- every primitive numeric field (`int`, `float`),
- every `bool` field.
Fields of type `UUID`, `datetime`, `Enum`, and `Literal` are deliberately NOT wrapped in `Strict` — Pydantic v2's JSON validator handles their canonical string representations correctly inside `model_validate_json(...)`, and global strictness on these types would reject normal JSON for no diagnostic value.
**Enforced by**: PBT-11 — for every concrete cross-process model, every field of type `int` / `float` / `bool` (including those nested via `list[T]` / `T | None`) is wrapped in `Strict`.
**Why**: Global `strict=True` rejects legitimate JSON (e.g., a `datetime` arriving as an ISO 8601 string), which would force every client to do string-juggling to satisfy a bus-error case that doesn't actually catch bugs. Per-field `Strict` on numeric and bool fields catches the bugs that matter — e.g., a producer that accidentally sends `"42"` instead of `42`, or `"true"` instead of `true` — without breaking the JSON shapes that are normal everywhere else.

### BR-BASE-06 — Versioning compatibility under `extra="forbid"`
**What**: Because cross-process models reject unknown fields, version-axis compatibility is constrained:
- **Major** bumps are required for any shape change (add, remove, rename, retype, narrow, change required/optional).
- **Minor** bumps are reserved for changes that are forward- and backward-compatible across deploys: constraint relaxations, description/example updates, JSON Schema metadata. **No new fields, no removed fields.**
- **Patch** bumps are documentation/internal-refactor only.
**Enforced by**: Documentation in `domain-entities.md` Section 5; the registry-validator-style CI check in U0 that diffs the OpenAPI / Pydantic JSON Schema between releases and flags anything claimed as minor that includes a field add/remove/rename.
**Why**: Calling a field-addition "minor" under `extra="forbid"` would silently break old consumers — exactly the failure Q1:E was introduced to prevent. Better to be honest about what minor can mean here than to ship a deceptively-named release.

---

## JOB — Queue job payload rules

### BR-JOB-01 — `attempt` starts at 1 and increments on retry
**What**: `ExtractionJob.attempt` and `MealPlanJob.attempt` are `>= 1`. The producer MUST set `attempt = 1` for the first dispatch and increment by 1 on retry.
**Enforced by**: Pydantic field constraint `Field(ge=1)`; documented in U1's job-dispatch component (C-05, C-08).
**Why**: Lets workers and observability tooling distinguish "first try" from "redelivery".

### BR-JOB-02 — `requested_at` is timezone-aware UTC
**What**: All `datetime` fields in U0 are tz-aware and normalised to UTC.
**Enforced by**: Validator on every `datetime` field that rejects naive values and converts non-UTC to UTC.
**Why**: Workers, queue, DB, and frontend live in different zones; mixing naive and aware times is a recurring footgun.

### BR-JOB-03 — `correlation_id` flows through the whole pipeline
**What**: Whatever `correlation_id` a job carries MUST be echoed back on the matching `ExtractionResult` / `MealPlanResult` / `JobFailure` and appear in every log line emitted while processing the job.
**Enforced by**: Documentation in U0; stage gates in U1 (logging middleware) and U2/U3 (worker logging adapters).
**Why**: Single-string log correlation across the dispatch → enqueue → consume → callback → persist chain.

### BR-JOB-04 — `idempotency_key` defaults to `job_id`
**What**: Producers SHOULD set `idempotency_key == job_id` unless they have a specific reason to dedupe across jobs (e.g., a manual reprocess). The contract permits either; U1's `/internal/*` handlers dedupe on this key alone.
**Enforced by**: Documentation in U0; behavioural rule asserted by U1's idempotency middleware.
**Why**: Q6:D — idempotency in the contract; convention keeps ops simple.

### BR-JOB-05 — `len(scan_paths) >= 1` for `ExtractionJob`
**Enforced by**: `Field(min_length=1)`. **Why**: a job with nothing to extract is a producer bug.

---

## CB — Worker callback payload rules

### BR-CB-01 — Callback `idempotency_key` matches the originating job
**What**: `ExtractionResult.idempotency_key` MUST equal the `idempotency_key` of the `ExtractionJob` that produced it. Same for `MealPlanResult` and `JobFailure`.
**Enforced by**: Documentation in U0; assertion in U2/U3 worker code (stage gate); U1's `/internal/*` handler treats mismatch as `IDEMPOTENCY_CONFLICT` (BR-ERR-04).
**Why**: U1 dedupes on idempotency_key only; if the worker invents a new one on retry, the dedupe breaks.

### BR-CB-02 — `duration_ms >= 0`
**Enforced by**: `Field(ge=0)`. **Why**: defends against clock skew between worker start/end measurements.

### BR-CB-03 — `classifier_version`, `extraction_llm_version`, `plan_llm_version`, `rag_retriever_version`, `calibrator_version` are non-empty strings matching `^[a-z0-9._\-]+$`
**Enforced by**: Pydantic regex validator on each field.
**Why**: These strings flow into audit logs and `RecipeDetail.plan_llm_version`-style provenance fields; whitespace and weird characters should not.

### BR-CB-04 — `JobFailure.error_code` MUST be terminal
**What**: `JobFailure` is only emitted after the retry budget is exhausted. The `error_code` MUST be one for which retry would not help (e.g., `VALIDATION_ERROR`, `INTERNAL_ERROR`, `UPSTREAM_TIMEOUT` after retry exhaustion). Transient errors MUST NOT produce `JobFailure`.
**Enforced by**: Stage gate on U2/U3 (worker error-handling code).
**Why**: U1 treats `JobFailure` as a terminal state and surfaces it to the admin UI; transient errors masquerading as `JobFailure` would generate spurious user-visible incidents.

---

## REC — Recipe entity rules (Q3:C)

### BR-REC-01 — `Recipe` is constructed only at admin approval
**What**: Code paths that promote `PartialExtractedRecipe` → `Recipe` exist only inside U1's C-06 Review Workflow. Workers MUST NOT instantiate `Recipe` directly.
**Enforced by**: Stage gate on U2/U3 (review of imports — `Recipe` should not be imported by worker code).
**Why**: Q3:C — the type IS the validity check; constructing `Recipe` outside the review flow defeats the type's purpose.

### BR-REC-02 — `Recipe.title` is non-empty after `.strip()`
**Enforced by**: Pydantic validator. **Why**: an approved recipe with an empty title is meaningless to the search/browse UI.

### BR-REC-03 — `Recipe.ingredients` and `Recipe.instructions` each have `len >= 1`
**Enforced by**: `Field(min_length=1)`.
**Why**: a "recipe" with no ingredients or no instructions cannot meet user-story acceptance criteria for S-09 (recipe detail page).

### BR-REC-04 — `Recipe.approved_at >= Recipe.created_at`
**Enforced by**: `model_validator(mode="after")` checks the inequality.
**Why**: time-travel approvals indicate a clock or migration bug.

### BR-REC-05 — `Recipe.{cuisine,course,dietary,season}` may be empty lists but not `None`
**What**: Use `[]` for "no labels of this kind", never `None`.
**Enforced by**: required fields with `default_factory=list` and Pydantic field type `list[LabelEntry]` (no `| None`).
**Why**: predictable iteration in templates and filter UI.

---

## VO — Value object rules

### BR-VO-01 — `Ingredient` invariants
**What**:
1. `name` is non-empty after `.strip()`.
2. `raw` is non-empty after `.strip()`.
3. If `quantity is not None` then `quantity >= 0`.
4. If `unit is not None` then `unit` is normalised: lowercased, trimmed, and one of the canonical units listed in `shared_contracts/units.py` OR an explicitly allowed local unit (`tsp`, `tbsp`, `cup`, `pinch`, `clove`, etc.).
5. Negative or zero quantities for non-zero units are rejected.
**Enforced by**: Pydantic validators (1–3, 5); registry-style check (4).
**Why**: U3's shopping-list aggregator and quantity-scaling logic depend on these invariants holding for every ingredient.

### BR-VO-02 — `LabelEntry` invariants
**What**:
1. `dimension` matches `^[a-z][a-z0-9_]*$`.
2. `value` matches `^[a-z][a-z0-9-]*$` (lowercase kebab-case, ASCII).
3. `(dimension, value)` MUST exist in the active `LabelRegistry` for that dimension at version `registry_version`.
4. `registry_version` is SemVer.
**Enforced by**: Pydantic validators 1, 2, 4; runtime registry lookup for 3 (BR-REG-04).
**Why**: prevents the typo / casing / drift class of bug Q5:E was introduced to fix.

### BR-VO-03 — `ConfidenceReport.overall_confidence` is in `[0.0, 1.0]`
**Enforced by**: `Field(ge=0.0, le=1.0)`. Same for every value in `field_confidence`.
**Why**: probabilities. PBT-03 round-trips this.

### BR-VO-04 — `ConfidenceReport` keys are stable
**What**: `field_confidence` and `extraction_method` use the same key set, drawn from the field names of `PartialExtractedRecipe` (excluding metadata fields). Keys outside this set are rejected.
**Enforced by**: Pydantic validator that compares to a constant `RECIPE_FIELD_NAMES`.
**Why**: keeps the review UI's per-field display predictable; catches refactor errors where a field is renamed in `PartialExtractedRecipe` but not in the report.

---

## REG — Label registry rules (Q5:E)

### BR-REG-01 — Registry files are loaded once and cached
**What**: `LabelRegistry` is loaded from disk on first access per process and cached. Hot-reload is not supported in this iteration.
**Why**: simplifies reasoning; registry changes ship as a U0 release.

### BR-REG-02 — Registry version is monotonic SemVer
**What**: A registry release MUST not decrease the version. Adding a label is a minor bump; removing a label requires marking it `deprecated_in` AND a major bump (which retires the old major).
**Enforced by**: A pre-commit / CI script `tools/validate_registry.py` that diffs the registry against the previous tag.
**Why**: gives consumers a reliable contract.

### BR-REG-03 — Deprecated labels validate but cannot be emitted
**What**: A `LabelEntry` whose `value` is `deprecated_in <= current_registry_version` validates as long as `registry_version` is `<` the deprecation version (i.e., the recipe was tagged before deprecation). New emissions of that value are rejected.
**Enforced by**: registry validator. Classifier output (U2 C-14) is post-processed against the registry; any deprecated label emitted by the classifier is dropped with a warning.
**Why**: keeps historical recipes valid (Q5:E "old recipes remain valid") while preventing fresh data from drifting.

### BR-REG-04 — `LabelEntry.registry_version` MUST point to a known registry release
**What**: Validator rejects values whose `registry_version` is not present in the registry's release history.
**Enforced by**: Pydantic validator on `LabelEntry`.
**Why**: a recipe pinned to a phantom registry version is unverifiable.

### BR-REG-05 — Registry values are ASCII lowercase kebab-case
**What**: matches `^[a-z][a-z0-9-]*$`. No spaces, no Unicode, no caps. Display strings live in `display_name`.
**Enforced by**: registry CI script + Pydantic validator at load time.
**Why**: avoids the `vegetarian` / `Vegetarian` / `veggie` / `végétarien` mess.

---

## ERR — Error response and exception-handler discipline (Q8:E)

### BR-ERR-01 — `ErrorResponse` is the only error shape on the wire
**What**: Every U1 endpoint (public AND `/internal/*`) MUST return `ErrorResponse` for every non-2xx response.
**Enforced by**: U1's stage gate (custom exception handlers for `RequestValidationError`, `HTTPException`, generic `Exception`) AND PBT-04: "every error response on every endpoint validates as `ErrorResponse`".
**Why**: Q8:E — without this rule, the shared shape is theoretical.

### BR-ERR-02 — `ErrorCode → HTTP status` mapping is fixed
**What**: `ErrorCode` values map to HTTP statuses per the table in `domain-entities.md` Section 2. Endpoints MUST NOT reuse a code with a different status.
**Enforced by**: A constant `ERROR_CODE_STATUS_MAP` in U0 that the U1 exception handlers use; PBT-05 round-trips every code through the map.
**Why**: clients can rely on `(code, status)` consistency for retry policy.

### BR-ERR-03 — `request_id` is always present
**What**: `ErrorResponse.request_id` is the value of the `X-Request-ID` header on the inbound request, or a fresh UUID if absent.
**Enforced by**: Stage gate on U1 (request-id middleware that runs before exception handlers).
**Why**: support and debugging require this string.

### BR-ERR-04 — Idempotency conflicts use `IDEMPOTENCY_CONFLICT`
**What**: A `/internal/*` callback whose `idempotency_key` has already been processed returns `409` with `code = IDEMPOTENCY_CONFLICT`. The body MUST include the original successful result's `created_at` in `details` so the worker can decide whether to log-and-drop.
**Why**: BR-CB-01 + at-least-once delivery; the worker needs unambiguous signal.

### BR-ERR-05 — Schema-version mismatches use `SCHEMA_VERSION_MISMATCH`
**What**: When BR-BASE-03 fires, U1 returns `409` with `code = SCHEMA_VERSION_MISMATCH` and `details = {"expected_major": "X", "received_major": "Y"}`.
**Why**: makes drift visible to ops without parsing free-form messages.

---

## PUB — Public REST DTO rules (Q7:C)

### BR-PUB-01 — All public DTOs use `alias_generator=to_camel`
**What**: Every model inheriting `PublicAPIModel` exposes camelCase fields on the wire.
**Enforced by**: BR-BASE-02 (config from base only) + a unit test that loads a sample of every public DTO and asserts JSON keys are camelCase.
**Why**: Q7:C; consistent client experience.

### BR-PUB-02 — Public DTOs are read by `populate_by_name=True`
**What**: A FastAPI request body using `RecipeDetail` accepts both `cookTimeMinutes` and `cook_time_minutes`. Output is always camelCase.
**Why**: ergonomic for tests and for any non-Angular client (e.g., curl).

### BR-PUB-03 — `meta.schema_version` on public responses
**What**: U1's response envelope wraps every public DTO in `{ meta: { schemaVersion, requestId, generatedAt }, data: ... }`. The envelope shape itself is part of U0 (`PublicResponse[T]`).
**Enforced by**: U1 middleware; PBT-06 round-trips every public response through the envelope.
**Why**: gives the frontend a stable place to read versioning and request id; keeps `T` clean.

---

## CONF — Confidence semantics

### BR-CONF-01 — `overall_confidence` is calibrated, not a raw model output
**What**: `ConfidenceReport.overall_confidence` is computed by U2's C-15 Confidence Calibrator from `field_confidence` plus a calibration model whose version is recorded in `calibrator_version`. It is NOT an arithmetic mean of `field_confidence`.
**Enforced by**: Stage gate on U2 (calibrator implementation). Documented in `business-logic-model.md`.
**Why**: arithmetic means produce uncalibrated, hard-to-threshold scores; a calibrator gives the review UI a meaningful priority signal.

### BR-CONF-02 — `ConfidenceLevel` derivation is centralised
**What**: `ConfidenceLevel` is computed exclusively by `shared_contracts.confidence.level_of(overall_confidence) -> ConfidenceLevel`. Other code MUST NOT reimplement the thresholds.
**Enforced by**: PBT-07 — random floats round-trip through the function and match the documented thresholds.
**Why**: thresholds may move; one place to change them.

---

## Cross-cutting Property-Based Test Catalogue

These PBT properties are required by the project's PBT extension and are stated here so the `business-rules.md` artefact for U0 has them in one place.

| Property ID | Statement |
|---|---|
| **PBT-01** | For every concrete cross-process model class `M` in `shared_contracts`, `M.model_config["extra"]` equals the value declared on `M.__base__`. (Strictness is per-field per BR-BASE-05; covered by PBT-11.) |
| **PBT-02** | For every cross-process model `M`, for any instance `m` produced by Hypothesis, `M.model_validate_json(m.model_dump_json()) == m`. |
| **PBT-03** | For every `ConfidenceReport` produced by Hypothesis, `0.0 <= overall_confidence <= 1.0` and every `field_confidence[k]` is in the same range. |
| **PBT-04** | (Lives in U1) For every endpoint and every non-2xx status, the response body validates as `ErrorResponse`. |
| **PBT-05** | (Lives in U1) For every `ErrorCode`, the HTTP status of the response equals `ERROR_CODE_STATUS_MAP[code]`. |
| **PBT-06** | (Lives in U1) For every public DTO `T` and every instance `t` produced by Hypothesis, the response envelope validates as `PublicResponse[T]` with `data == t`. |
| **PBT-07** | For every `f` in `[0.0, 1.0]`, `level_of(f)` returns `HIGH`/`MEDIUM`/`LOW` per the documented thresholds, and is monotonically non-decreasing in `f`. |
| **PBT-08** | For every `Ingredient` produced by Hypothesis, `name.strip() != ""`, `raw.strip() != ""`, and if `quantity is not None` then `quantity >= 0`. |
| **PBT-09** | For every `LabelEntry` produced by Hypothesis (drawn from the active registry), validation accepts it; for any `value` not in the registry, validation rejects it. |
| **PBT-10** | For every cross-process payload that loses any field during `dump → load`, the test fails (catches accidental `extra="ignore"` regressions). |
| **PBT-11** | For every concrete cross-process model class `M`, every field of type `int` / `float` / `bool` (including those nested through `list[T]` and `T \| None`) carries a `Strict` marker (`StrictInt`/`StrictFloat`/`StrictBool` or `Annotated[T, Strict()]`). Fields of type `UUID`, `datetime`, `Enum`, `Literal` MUST NOT be wrapped in `Strict`. |
| **PBT-12** | For every `MealPlanResult` produced by Hypothesis, `model_dump_json()` emits snake_case keys throughout (no camelCase leakage from `PlanRequest` or any nested type), and `MealPlanResult.model_validate_json(...)` accepts only snake_case input. |
| **PBT-13** | (Added at U0 NFR Design stage; correctness property for the fast path per DP-U0-PERF-01.) For every concrete subclass `M` of `CrossProcessModel` and every Hypothesis-generated valid instance `m`: `parse_json(m.model_dump_json(), M)` returns a model equal to `m`. **Correctness only — no timing assertions inside the property.** Lives in `tests/property/test_pbt_13_fast_path.py` and runs in the `fast` CI job. The PERF-01 wall-clock budget is enforced separately by `tests/perf/test_validation_latency.py` with stable fixtures (in the `perf` CI job). |

PBT-04, PBT-05, PBT-06 are stated here because they govern shapes defined in U0, but they execute in U1's test suite where there's an actual FastAPI app to exercise. PBT-13 was added at the U0 NFR Design stage (Q10:D), then narrowed at the same stage's revision pass to be correctness-only after the original wording was caught conflating Hypothesis property testing with wall-clock timing. PBT-13 exercises the cross-unit fast-path convention recorded under cross-unit obligation X-NFRD-03.

---

## Rules with External Enforcement Points

Several rules above are stated authoritatively in U0 but cannot be verified by U0's own test suite — they require runtime context (request handlers, log emitters, import-policy lints) that lives in the consumer units. U0 OWNS the rule; the consumer unit's Functional Design and test suite OWN the enforcement point.

| Rule | Enforced in |
|---|---|
| BR-JOB-03 (`correlation_id` in every log line) | U1, U2, U3 logging adapters |
| BR-CB-01 (`idempotency_key` matches originating job) | U2/U3 worker code; U1 `/internal/*` middleware |
| BR-CB-04 (`JobFailure` only for terminal errors) | U2/U3 error-handling code review |
| BR-REC-01 (`Recipe` constructed only in C-06) | U2/U3 (no `Recipe` import); U1 (sole construction site) |
| BR-ERR-01..05 (every error path uses `ErrorResponse`) | U1 custom exception handlers; U1 PBT-04, PBT-05 |
| BR-PUB-03 (`meta` envelope on public responses) | U1 response-envelope middleware; U1 PBT-06 |
| BR-CONF-01 (`overall_confidence` is calibrated) | U2 calibrator implementation |
| BR-REG-03 (deprecated labels validate but cannot be emitted) | U2 C-14 post-processing |

**Stage-gate obligation on the consumer**: when each of U1, U2, U3 reaches its own Functional Design stage, that unit's `business-rules.md` MUST mirror the U0-owned rules with explicit cross-references back to U0 (e.g., "BR-ERR-01 (mirror of U0 BR-ERR-01) — U1 implements custom exception handlers for `RequestValidationError`, `HTTPException`, generic `Exception` …"). The mirror requirement is part of the consumer's stage-gate checklist, not U0's.

This split is intentional: U0 stays small, opinion-bearing, and easy to reason about; the units that own the runtime context own the runtime enforcement.

---

## Stage-Gate Checklist

When U0's NFR Requirements stage runs next, the following must already be true (this stage's exit criteria):

- [ ] All ten Q-decisions reflected as concrete code or constants in `shared_contracts/`.
- [ ] Every entity in `domain-entities.md` has a corresponding rule in this document, or is documented as "no rules beyond field types".
- [ ] PBT-01 through PBT-03, PBT-07 through PBT-13 implemented and passing in U0 CI (PBT-13 added at U0 NFR Design stage).
- [ ] Registry validator script (`tools/validate_registry.py`) implemented and wired into pre-commit.
- [ ] No model in `shared_contracts` violates BR-BASE-01 / BR-BASE-02 / BR-BASE-04.
