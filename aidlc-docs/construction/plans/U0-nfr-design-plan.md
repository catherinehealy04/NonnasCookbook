# U0 Shared Contracts — NFR Design Plan

**Unit**: U0 Shared Contracts (`shared-contracts/`)
**Type**: Internal Python library — no runtime, no I/O, no state of its own
**Driving NFRs**: see `aidlc-docs/construction/U0-shared-contracts/nfr-requirements/nfr-requirements.md`
**Driving business rules**: see `aidlc-docs/construction/U0-shared-contracts/functional-design/business-rules.md`

NFR Design for a data-only library is mostly about **how the package is organised and which patterns enforce the NFR contracts**. Most "design patterns" you'd see for a service unit (circuit breakers, retries, bulkheads) are owned by the *consumers* (U1/U2/U3), not by U0. This plan therefore concentrates on:

- Package & module layout (drives MAINT, EVO, REL)
- Registry internal data structure & load lifecycle (drives MEM, REL)
- Pydantic configuration discipline (drives PERF, REL, OBS)
- Exception hierarchy & error-code surface (drives REL, OBS)
- Regex / field-cap centralisation (drives SEC, MAINT)
- Correlation helpers (drives OBS)
- Test & tooling layout (drives MAINT)
- JSON parsing path consumers should adopt (drives PERF)

Each question lists options A/B/C/D (with E if useful) and a **Recommendation** calibrated for a single-contributor portfolio project that values learning value, demonstrable rigour, and low operational drag.

---

## Plan Checklist

- [x] Q1 — B (boundary-grouped sub-packages + `_internal/`)
- [x] Q2 — C (`dict[(dimension, version), RegistrySnapshot]`, frozen dataclass)
- [x] Q3 — A (eager at import)
- [x] Q4 — D (two abstract base classes + class-level `_BOUNDARY` marker)
- [x] Q5 — C (taxonomic two-level; not inheriting from `pydantic.ValidationError`)
- [x] Q6 — B (revised) (`StrEnum` single source of truth)
- [x] Q7 — C (`BoundedPattern(pattern, max_length=...)` helper)
- [x] Q8 — C (central `_internal/caps.py`; `MAX_PAYLOAD_BYTES` public)
- [x] Q9a — C (free function + method on `CrossProcessModel`)
- [x] Q9b — C (free function `error_context(exc)` + method `exc.to_log_fields()`)
- [x] Q10 — D (`parse_json[T]` helper + new PBT-13)
- [x] Q11 — C (`shared_contracts.testing.strategies`)
- [x] Q12 — C (auto-generated migration-guide starter)
- [x] No ambiguities → generate NFR design artefacts
- [ ] User approval received

---

## Q1 — Package layout

How is `shared_contracts/` carved up internally? This drives MAINT (where things live, import surface), EVO (what counts as a public-API change vs internal), and the discoverability of the contract package for the three consumers.

- **A.** Flat package: `shared_contracts/__init__.py` re-exports everything; one big `models.py`, one `errors.py`, one `registry.py`. Smallest surface.
- **B.** Boundary-grouped sub-packages: `shared_contracts/jobs/`, `shared_contracts/callbacks/`, `shared_contracts/public/`, `shared_contracts/registry/`, `shared_contracts/errors/`. Each sub-package has its own `__init__.py` re-exports. Mirrors the boundary classification in `domain-entities.md`.
- **C.** Concept-grouped: `shared_contracts/recipe/`, `shared_contracts/mealplan/`, `shared_contracts/version/`, `shared_contracts/registry/`, `shared_contracts/errors/`. Mirrors the domain rather than the boundary.
- **D.** Hybrid: top-level `shared_contracts/` exposes the public API; `_internal/` houses helpers, regex patterns, caps, version envelope plumbing. Public re-exports curated explicitly in `shared_contracts/__init__.py`.

**Recommendation**: **B** + a small `_internal/` for helpers (so effectively B with a touch of D). The boundary classification is the **load-bearing distinction** in U0 (CP-Queue / CP-Callback / CP-Public / IP-Internal). Putting it in the import path makes "is this a cross-process model?" answerable from the import line, which keeps PBT-12 (no camelCase leak across boundaries) easy to maintain. `_internal/` keeps regex patterns, caps, and version envelope plumbing out of the public surface so `from shared_contracts import *` stays clean. **Note**: even with B, consumers should import from the top-level `shared_contracts` (which re-exports), not from sub-packages directly — the sub-package layout is an implementation detail we reserve the right to refactor under SemVer minor.

[Answer]:

---

## Q2 — Registry internal data structure

`LabelRegistry.is_known(dimension, value, version)` must be O(1) (NFR-U0-MEM-03). What's the in-memory shape?

- **A.** `dict[(dimension: str, version: str), frozenset[str]]` — flat tuple key, single-level lookup. Simplest.
- **B.** `dict[str, dict[str, frozenset[str]]]` — nested by dimension then version. Slightly more idiomatic for "give me everything for dimension X".
- **C.** `dict[(dimension, version), RegistrySnapshot]` where `RegistrySnapshot` is a frozen dataclass wrapping `frozenset[str]` (active values), `frozenset[str]` (deprecated), `dict[str, str]` (deprecation reasons), and metadata. Carries the deprecation surface BR-REG-03 needs.
- **D.** SQLite in-memory database. Composable queries, but loaded into every worker process at startup. Overkill for hash lookups.

**Recommendation**: **C** — the registry doesn't only answer "is this known?"; it also has to answer "is this deprecated?", "what's the recommended replacement?", and "what version is currently active?" (per BR-REG-03 and BR-REG-04). Wrapping the per-(dimension, version) state in a frozen `RegistrySnapshot` makes those lookups type-safe, immutable, and still O(1). The outer `dict[(dimension, version), RegistrySnapshot]` keeps lookup keyed off the tuple already in the API surface.

[Answer]:

---

## Q3 — Registry load lifecycle

The registry has to be in memory before any model validates, but who triggers the load and when?

- **A.** **Eager at import** — `shared_contracts.registry` reads YAML files at module import time. Predictable; the cost is paid once per process at startup; matches the NFR-U0-MEM-02 < 100 ms cold-load budget. Downside: any registry parse failure crashes import (which is arguably the *right* thing — `LabelRegistry` is required infrastructure).
- **B.** **Lazy on first lookup** — load a dimension when first asked. Cheaper if a process never needs all dimensions. Downside: first request after worker restart pays the cost; obscures load failures until first call.
- **C.** **Explicit `init_registry()`** — consumers call once at startup. Most flexible (lets U1/U2/U3 control when), but easy to forget; first model-validate without init becomes an error.
- **D.** Same as A, but loaded data is **also embedded as a Python module** (registry → generated `_registry_data.py` at build time, no YAML parse at import). Eliminates YAML at runtime entirely.

**Recommendation**: **A** — for a portfolio project with three consumer processes, eager-at-import is the simplest model that satisfies BR-REG-01 (registry cached for the lifetime of the process). It surfaces parse failures at the earliest possible moment (import time) rather than mid-request. The 100 ms cold-load budget makes "saved by being lazy" a non-issue at this scale. Option D is a real optimisation if registry parse becomes a measurable startup cost, but it adds a build step and a generated file — not worth it yet.

[Answer]:

---

## Q4 — Pydantic config inheritance pattern

BR-BASE family rules (`extra=forbid`, `frozen=True` for value objects, selective per-field `Strict()`, snake_case at IP/CP-Internal boundary, camelCase aliases at CP-Public boundary) all flow through Pydantic `model_config`. How is the config kept consistent across ~20 models?

- **A.** Each model declares its own `model_config = ConfigDict(...)` — explicit but repetitive; risk of drift if a rule is added later.
- **B.** Two abstract base classes — `CrossProcessModel` (extra=forbid, frozen=True, populate_by_name=False, snake_case) and `PublicAPIModel` (extra=forbid, populate_by_name=True, by_alias=True for response, camelCase aliases). Every concrete model inherits one of them. PBT-12 enforces no leaks.
- **C.** Three abstract base classes mirroring boundary tiers: `QueueJobModel`, `CallbackModel`, `PublicAPIModel`, plus `InternalValueObject` for VO-Internal. Maximum specificity.
- **D.** Same as B, but each base class also publishes a class-level constant `_BOUNDARY: BoundaryKind` (CP-Queue / CP-Callback / CP-Public / IP-Internal) that PBT-12 reads to pick the right invariants.

**Recommendation**: **D** — base classes B already capture the *config* difference (`populate_by_name`, alias generator, etc.); the additional `_BOUNDARY` marker turns the boundary classification from prose in `domain-entities.md` into a runtime-introspectable property. PBT-12, the snake_case-leak property test, can iterate `__subclasses__()` and check each model against the rules for its declared boundary. This makes the rule **machine-checked** rather than review-checked, which is the kind of rigour that reads well in a portfolio. Choose C only if there turn out to be config differences we haven't anticipated between Queue and Callback (right now there aren't).

[Answer]:

---

## Q5 — Exception hierarchy shape

NFR-U0-OBS-01 requires typed exceptions; NFR-U0-REL-01..03 list specific cases (`SchemaVersionMismatchError`, `UnknownLabelError`, `DeprecatedLabelEmittedError`, plus validation wrappers). What's the hierarchy?

- **A.** **Flat** — one `class FooError(Exception)` per case. No common base. Consumers `except FooError, BarError`.
- **B.** **Single base** — `class U0Error(Exception)` is the root; every U0 typed exception inherits. Consumers can `except U0Error` for blanket "something contract-side blew up", or catch specific subclasses.
- **C.** **Taxonomic** — `U0Error` → `SchemaError` (version mismatch family), `RegistryError` (unknown / deprecated label family), `ContractValidationError` (boundary-strictness violations). Concrete classes inherit two levels deep.
- **D.** **Pydantic-aware** — same as C, but `ContractValidationError` also inherits from `pydantic.ValidationError` so FastAPI's existing handler treats it correctly. Other branches inherit only from `U0Error`.

**Recommendation**: **C** — a single root makes blanket-catch possible (useful for U1/U2/U3 metric collectors), and the two-level taxonomy maps cleanly to the three families NFR-U0-REL groups. Inheriting from `pydantic.ValidationError` (option D) is tempting but lossy: it means a U0-internal `SchemaVersionMismatchError` would be caught by FastAPI's default 422 handler with a Pydantic-shaped body, bypassing the shared `ErrorResponse` model that BR-ERR-01 requires. Better: U0 errors are their own family; U1's `RequestValidationError` handler (mandated by BR-PUB-04 / Q8:E in functional design) translates Pydantic's validation errors into `ErrorResponse` separately.

[Answer]:

---

## Q6 — Error-code registry strategy

`ErrorResponse.code` is a stable string consumers pattern-match on. BR-ERR codes need to be defined somewhere both U0 itself (for self-raised errors) and U1's exception handler can use.

- **A.** Plain string constants (`SCHEMA_VERSION_MISMATCH = "SCHEMA_VERSION_MISMATCH"`) in `shared_contracts/errors/codes.py`.
- **B.** `StrEnum` (`class ErrorCode(StrEnum): SCHEMA_VERSION_MISMATCH = "SCHEMA_VERSION_MISMATCH"; ...`) — typed, IDE autocompletes, can iterate. Used directly as the `ErrorResponse.code: ErrorCode` field type. Pydantic v2 serialises `StrEnum` cleanly (string on the wire), validates incoming strings against the enum membership, and exposes the closed set in JSON Schema as `enum: [...]`. **Single source of truth for runtime, validation, and schema.**
- **C.** `Literal["SCHEMA_VERSION_MISMATCH", "UNKNOWN_LABEL", ...]` type alias used by `ErrorResponse.code: ErrorCodeLiteral`. Validates at the type level; at runtime the field is a plain string. Closed enum at the schema boundary, but raise sites have no enum to import — they just write magic strings.
- **D.** ~~Both B and C~~ — keeping a `StrEnum` *and* a generated `Literal` alias for the same closed set is duplicate representation. Pydantic already does everything C would give us when the field is typed as the `StrEnum` directly; the second representation only adds drift risk.

**Recommendation (revised)**: **B** — `StrEnum` is the single source of truth. Use it as the field type on `ErrorResponse.code`; Pydantic v2 handles validation and JSON Schema generation cleanly without a parallel `Literal`. Raise sites get autocomplete and typo protection (`raise ContractError(code=ErrorCode.SCHEMA_VERSION_MISMATCH, ...)`); inbound JSON validates against the enum membership for free; consumers iterate `ErrorCode` if they want a list. Earlier draft recommended D; that was over-engineered — corrected per reviewer feedback.

[Answer]:

---

## Q7 — Regex pattern storage

NFR-U0-SEC-02 requires anchored, simple regex patterns; the pre-commit lint walks all patterns in U0. Where do the patterns live?

- **A.** **Inline** in each Pydantic field validator using `Field(pattern=r"...")`. Lint walks the AST.
- **B.** **Centralised** in `shared_contracts/_internal/patterns.py` — every regex used anywhere in U0 is defined as a module-level `Pattern` constant, compiled once at import. Field validators reference the constant. Lint walks one file.
- **C.** Same as B, but each pattern is wrapped in a `BoundedPattern` helper that asserts `max_length` is also passed at the field-validator site (so the lint can verify "every regex-validated field has a length cap" mechanically).

**Recommendation**: **C** — centralisation makes the lint trivial and makes the patterns themselves discoverable. The `BoundedPattern` wrapper turns NFR-U0-SEC-02's "max_length + simple anchored regex is the real defense" into a single API that's hard to use incorrectly. A field validator written as `BoundedPattern(KEBAB_CASE, max_length=64)` is self-documenting; the lint just checks every `BoundedPattern(...)` call passes a `max_length`. Worth the ~30 lines of helper code for a portfolio project that wants to **show** secure-by-construction patterns rather than rely on documentation.

[Answer]:

---

## Q8 — Field-cap constants

Many string and list fields share caps (e.g., a 64-char limit for identifiers, a 2 000-char limit for free-text instruction lines, a 200-element limit for ingredient lists). Where do the cap constants live?

- **A.** Inline `max_length=64` literals in every field. Repetitive; risk of inconsistency.
- **B.** Centralised `shared_contracts/_internal/caps.py` — named constants (`IDENTIFIER_MAX = 64`, `STEP_TEXT_MAX = 2_000`, `INSTRUCTION_LIST_MAX = 200`, `MAX_PAYLOAD_BYTES = 1_048_576`), consumed everywhere. Single source of truth.
- **C.** Same as B, but **also exported from the package** so U1's FastAPI body-cap middleware can read `MAX_PAYLOAD_BYTES` from U0 directly instead of duplicating the value.

**Recommendation**: **C** — centralisation per B is the obvious move; making the boundary-relevant ones (`MAX_PAYLOAD_BYTES`) part of the public package surface lets U1 wire its FastAPI middleware to the same constant U0 enforces (NFR-U0-SEC-01 cross-mirror). The other caps (`IDENTIFIER_MAX`, etc.) stay under `_internal` because they're enforcement details, not contract surface.

[Answer]:

---

## Q9a — `correlation_fields(model)` helper API shape (NFR-U0-OBS-02)

NFR-U0-OBS-02 specifies `shared_contracts.logging.correlation_fields(model)` — a helper that extracts structured-log keys (`correlation_id`, `job_id`, `model_name`, `schema_version`) **from a cross-process model instance**. The earlier draft of this question conflated this helper with an exception-side log helper; they are different concerns and are now split (see Q9b for the exception-side helper).

This question is only about the model-side helper (`correlation_fields(model)`).

- **A.** Free function `correlation_fields(model: BaseModel) -> dict[str, Any]` in `shared_contracts/logging.py`. Inspects the model: reads `correlation_id` and `job_id` directly off the model, derives `model_name` from `type(model).__name__`, and reads `schema_version` from the version envelope (BR-BASE-01). Raises `TypeError` if the model has no `correlation_id` (not a cross-process job/callback).
- **B.** Method on a `CorrelatableMixin` mixin that `CrossProcessModel` (Q4) inherits from. Same return shape; method form (`model.correlation_fields()`) for fluent use at log sites.
- **C.** Both A and B — free function and method, same backing implementation. Method for fluent use, free function for cases where the model came from somewhere up the stack and you don't want to assert it's a `CrossProcessModel` at the call site.
- **D.** Auto-injecting `logging.LoggerAdapter` that pulls correlation fields off any model in scope. Heavy; consumers must opt in.

**Recommendation**: **C** — same implementation, two call shapes for ~zero extra code. The method form reads well in handler/worker code (`logger.info("processed", extra=job.correlation_fields())`); the free function form is useful when you've got the model from a generic `BaseModel`-typed parameter. The fluent method only exists on `CrossProcessModel` (Q4), so the type system tells you whether `.correlation_fields()` is even available — which is the right answer for "this is only meaningful for cross-process payloads". `LoggerAdapter` (D) is a future upgrade path once we see how U1/U2/U3 emit logs at their own NFR Design stages.

[Answer]:

---

## Q9b — Exception-side log context helper (NFR-U0-OBS-01 companion)

NFR-U0-OBS-01 mandates typed exceptions carrying structured fields (`expected_major`, `received_major`, `dimension`, `value`, etc.). Consumers want a uniform way to turn one of those exceptions into a `dict` they can splat into a structured logger. This is **not** the model-side `correlation_fields(model)` from Q9a — the inputs are different (exception vs model) and the output keys are different (error context vs identity context).

- **A.** Free function `error_context(exc: U0Error) -> dict[str, Any]` in `shared_contracts/logging.py`. Reflects over the exception's instance attributes (excluding private and inherited-from-`Exception`). Returns `{"error_code": exc.code, "error_type": type(exc).__name__, **exc_specific_fields}`.
- **B.** Method on the `U0Error` base — `exc.to_log_fields()` — returns the same dict. Lives next to the exception class.
- **C.** Both A and B — same implementation, two call shapes (free function for cases where you've caught a generic `Exception` and isinstance-checked it; method for fluent use).
- **D.** Skip the dedicated helper — let consumers write their own. NFR-U0-OBS-01 only requires that the structured fields exist on the exception; how they're logged is the consumer's problem.

**Recommendation**: **C** — symmetrical with Q9a (free function + method), and consumers (U1's exception handler, U2/U3 worker error sinks) all need the same dict-shaped output. Doing it once in U0 means every consumer logs identical keys for the same exception class, which is what makes the events correlatable across services. Combined with Q9a, the convention becomes:

```python
except SchemaVersionMismatchError as exc:
    logger.warning(
        "schema version mismatch",
        extra={**job.correlation_fields(), **exc.to_log_fields()},
    )
```

— two helpers, one merge, every consumer writing the same pattern.

[Answer]:

---

## Q10 — JSON parsing path recommended to consumers

Pydantic v2 has two routes from bytes to model: `Model.model_validate_json(raw_bytes)` (Pydantic-native, single C-extension call) and `Model.model_validate(json.loads(raw_bytes))` (Python `json` then Python validate, double-pass). NFR-U0-PERF-01 budgets are reachable on the first; the second is ~2–3× slower on large payloads. Whose responsibility is it to choose?

- **A.** No guidance — consumers pick. Risks PERF-01 budgets being missed at the consumer layer.
- **B.** **Documentation only** — `tech-stack-decisions.md` and a `docs/usage.md` recommend `model_validate_json`. Consumers are trusted to follow.
- **C.** **Helper function** — U0 ships `parse_json[T](raw: bytes, cls: type[T]) -> T` that wraps `model_validate_json` with consistent error handling (translates `pydantic.ValidationError` into `ContractValidationError` per Q5:C). Documentation says "always go through `parse_json`".
- **D.** Same as C, plus PBT-13 (new property) — every U0 cross-process model is round-trip-tested through `parse_json` to enforce PERF-01 budgets at the unit level.

**Recommendation**: **D** — turns "use the fast path" from a doc convention into a tested invariant, which matches the rest of U0's enforcement style (BR-* + PBT-*). The helper costs ~10 lines, and bundling `pydantic.ValidationError` translation through it gives every consumer the same error shape (NFR-U0-OBS-01 cross-mirror). PBT-13 is added to `business-rules.md` as a new property; the perf job (NFR-U0-MAINT-04) gains one assertion per cross-process model.

*Note*: if you'd rather not add another PBT, **C** is the honest minimum — it gets the helper and the consistent error wrapping without the property test.

[Answer]:

---

## Q11 — Hypothesis strategy / factory layout

PBT-01..PBT-13 (after Q10:D adds PBT-13) need ~20 Hypothesis strategies — one per cross-process model plus value objects. Where do they live?

- **A.** Inline in each test file. Repetitive; strategies that build a `MealPlanResult` reappear in every meal-plan property test.
- **B.** Centralised `shared_contracts/tests/strategies.py` — every domain entity has a `recipe_strategy()`, `meal_plan_strategy()`, etc. Tests import them.
- **C.** Same as B, but strategies are **also published as a public test helper** under `shared_contracts.testing.strategies` — usable by U1/U2/U3 tests too (so a U1 test can build a realistic `ExtractionJob` without rewriting the strategy).
- **D.** `factory_boy` factories instead of Hypothesis strategies — example-based fixtures, separate property tests.

**Recommendation**: **C** — one of the higher-leverage decisions for a portfolio project that wants to demonstrate test rigour. Sharing strategies across U0/U1/U2/U3 means every consumer gets realistic test data for free; it also means the strategies themselves get more PR scrutiny because more tests depend on them. Published under `shared_contracts.testing.*` is a Python convention that signals "test-only; not part of the runtime contract" — `pyproject.toml` can put `testing` under an `[project.optional-dependencies.testing]` extras to keep it out of production installs if we ever care to. Hypothesis over `factory_boy` is non-negotiable given the PBT extension is enabled.

[Answer]:

---

## Q12 — Migration-guide template

NFR-U0-MAINT-06 + NFR-U0-EVO-02 require a migration guide on every U0 major bump (`docs/migrations/{from}-to-{to}.md`). What's the required structure?

- **A.** Free-form markdown — author writes whatever they like.
- **B.** Templated checklist with required sections: "Breaking changes" (one per BR diff), "Required code changes per consumer" (U1, U2, U3), "Order of operations during rollout", "Rollback procedure". `tools/release.sh` checks the file exists and contains all four section headers.
- **C.** Same as B, plus the release script auto-generates a starter file from the shape diff produced by `tools/validate_release.py` so the author starts with a partially-populated checklist.

**Recommendation**: **C** — a one-developer project will skip writing migration guides as soon as the friction is non-trivial. Auto-generating the starter file means the author only edits the prose; the structural sections come from the shape diff for free. Release blocked unless the file exists *and* every required section is non-empty (NFR-U0-EVO-02's stage gate).

[Answer]:

---

## Notes

- All answers feed `nfr-design-patterns.md` (the canonical NFR-design document for U0) and `logical-components.md` (package layout, sub-modules, helper modules, exception classes, registry data structures).
- The boundary classification from `domain-entities.md` (CP-Queue / CP-Callback / CP-Public / IP-Internal) is the load-bearing concept; multiple questions reference it.
- New property tests (PBT-12 referenced in Q4, PBT-13 added in Q10:D) are mirrored back into `business-rules.md` at artefact-generation time.
- Cross-unit obligations (U1 reading `MAX_PAYLOAD_BYTES` from U0 in Q8:C; U1's `RequestValidationError` handler in Q5:C; consumer test packages importing `shared_contracts.testing.strategies` in Q11:C) are added to `domain-entities.md` Section 12 ("Rules Owned by U0 but Enforced Outside U0") at artefact-generation time, consistent with the cross-unit principle established in U0 Functional Design.
