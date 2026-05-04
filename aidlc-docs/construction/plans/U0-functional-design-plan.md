# U0 Shared Contracts — Functional Design Plan

**Unit**: U0 Shared Contracts (`shared-contracts/`)
**Type**: Internal Python library — Pydantic schemas only, no business logic
**Consumers**: U1 Backend API, U2 Extraction Worker, U3 Meal Plan Worker

This plan covers the questions that must be answered before generating functional-design artefacts (`business-logic-model.md`, `business-rules.md`, `domain-entities.md`). U0 is data-only; "business logic" here means **schema rules and validation invariants**, not algorithms.

Each question lists options A/B/C/D/E and a **Recommendation** calibrated for a single-contributor portfolio project that values learning value, demonstrable rigor, and low operational drag.

---

## Plan Checklist

- [x] Q1 answered — E (versioned cross-process payloads)
- [x] Q2 answered — E (strict at both cross-process boundaries)
- [x] Q3 answered — C (PartialExtractedRecipe vs Recipe)
- [x] Q4 answered — D (overall + per-field ConfidenceReport)
- [x] Q5 answered — E (Enum + versioned LabelRegistry)
- [x] Q6 answered — D (idempotency_key + at-least-once docs)
- [x] Q7 answered — C (snake_case for jobs; camelCase for public API)
- [x] Q8 answered — E (shared ErrorResponse + mandatory exception handlers + PBT-04)
- [x] Q9 answered — B (structured Ingredient with raw preserved)
- [x] Q10 answered — A (Pydantic v2)
- [x] No ambiguities → generate functional-design artefacts
- [ ] User approval received

---

## Q1 — Schema versioning policy

How do we evolve `ExtractionJob` / `MealPlanJob` / `/internal/*` callback DTOs / public-API DTOs without breaking workers or clients already running an older version?

**Cross-process boundaries in this architecture** (where producer and consumer can be on different deploys, so version drift is possible):
1. **Queue jobs** — backend → workers via Redis (`ExtractionJob`, `MealPlanJob`)
2. **Worker callbacks** — workers → U1 `/internal/*` HTTP endpoints (`ExtractionResult`, `MealPlanResult`)
3. **Public REST API** — Angular frontend → U1 (covered by OpenAPI versioning, separate concern)

**In-process boundary** (single deploy, no drift possible):
- DTOs the backend hands to itself within one FastAPI process

- **A.** Single global `schema_version: str` field on every job + DTO; consumers reject mismatched majors.
- **B.** SemVer per schema, embedded as a literal field default (e.g., `schema_version: Literal["1.0"] = "1.0"`); consumers accept any patch within their pinned major.
- **C.** No version field; workers and backend deploy together so contracts are always in lockstep.
- **D.** Version only on queue jobs; no version on `/internal/*` callbacks or intra-API DTOs.
- **E.** Version on **all** cross-process payloads — both queue jobs **and** `/internal/*` callback DTOs — using the Literal-default SemVer pattern from B; no version on intra-API in-process DTOs.

**Recommendation (revised)**: **E** — `/internal/*` callbacks are just as cross-process as queue jobs (worker and backend deploy independently and could drift), so they need the same versioning treatment. Skip versioning only for the truly in-process DTOs where drift is structurally impossible.

[Answer]: E (recommended)

---

## Q2 — Validation strictness

What does Pydantic do when it receives unexpected fields or coercible-but-wrong-typed values? Same boundary classification as Q1: cross-process boundaries are queue jobs **and** `/internal/*` callbacks; intra-API in-process DTOs are not cross-process.

- **A.** `extra="forbid"` + `strict=True` everywhere — reject everything ambiguous.
- **B.** `extra="ignore"` + Pydantic's default coercion — be liberal in what we accept.
- **C.** `extra="forbid"` for queue-job payloads only; `extra="ignore"` for `/internal/*` callbacks and internal DTOs; default coercion throughout.
- **D.** `extra="forbid"` everywhere; default coercion (no `strict=True`).
- **E.** `extra="forbid"` + `strict=True` at **both** cross-process boundaries (queue jobs AND `/internal/*` callbacks); `extra="ignore"` + default coercion for intra-API in-process DTOs only.

**Recommendation (revised)**: **E** — match the boundary classification from Q1. Independently deployed workers posting to U1 must not have fields silently dropped or types silently coerced; that's exactly the class of bug strictness exists to prevent.

[Answer]: E (recommended) 

---

## Q3 — Required vs optional fields for partially-extracted recipes

A recipe coming back from the extraction worker may be incomplete (e.g., title found but ingredient list illegible). How do we represent that?

- **A.** Most fields optional (`Optional[...]`), with a separate `ConfidenceReport` saying which were extracted vs guessed vs missing.
- **B.** All fields required, with sentinel values like `"unknown"` or `[]` for missing data.
- **C.** Two schemas: `PartialExtractedRecipe` (everything optional, used during review) and `Recipe` (validated, used after admin approval).
- **D.** All fields required at the API boundary; the worker fills in defaults for missing fields and raises a flag in `ConfidenceReport`.

**Recommendation**: **C** — partial-vs-validated distinction is exactly what the review workflow (C-06) enforces, and types make the distinction self-documenting. Slightly more code than A but much clearer downstream.

[Answer]: C (recommended)

---

## Q4 — Confidence representation

How do we represent extraction/classification confidence?

- **A.** Single `confidence: float` (0.0–1.0) per recipe.
- **B.** Per-field `confidence: Dict[str, float]` mapping field name → score.
- **C.** Structured `ConfidenceReport` object with per-field scores **and** a calibrated overall score (separate from raw model output).
- **D.** Both: a top-level `overall_confidence: float` plus per-field details in `ConfidenceReport`.

**Recommendation**: **D** — overall score for sorting/filtering in the review UI; per-field detail when an admin clicks in. Matches what C-15 Confidence Calibrator already needs to produce.

[Answer]: D (recommended)

---

## Q5 — Enum extensibility for category dimensions

Categories (cuisine, course, dietary tags, season, etc.) come from your custom multi-label classifier (C-14). Will the label set change over time?

**Risk if we just use plain strings without a registry**: classifier output drifts (typos, near-duplicates like `vegetarian` vs `Vegetarian` vs `veggie`), old recipes carry labels that no longer exist, and the frontend's filter UI fragments. This is a real data-quality problem, not just a typing nicety.

- **A.** Hard `Enum` per dimension; adding a label is a contracts release.
- **B.** `Enum` for stable dimensions + free-form `str` for evolving ones, no registry. *(Drift risk: high.)*
- **C.** All dimensions as `str` with a documented vocabulary; classifier output is validated against a registry at runtime, not at the type level.
- **D.** `Enum` everywhere, but include an `OTHER` member as a safety valve for novel labels.
- **E.** `Enum` for stable dimensions (`MealPlanType`, `UserRole`, `ProcessingStatus`, `ReviewStatus`) **+ a versioned `LabelRegistry` shipped inside U0** for evolving dimensions (cuisine, course, dietary tags, season, etc.). The registry is a YAML/JSON file under `shared_contracts/registries/{dimension}.yaml` with a `version` field; Pydantic validators on classifier-emitted fields look up the active registry version and reject unknown labels. Adding a label is a registry bump (a U0 release, but a tiny one — no schema change). Deprecated labels stay in the registry with `deprecated_in: <version>` so old recipes remain valid.

**Recommendation (revised)**: **E** — closed enums where the set is genuinely closed; a typed, versioned registry where the set evolves. This buys runtime validation, deprecation tracking, and a single source of truth for what labels exist this week, without making every classifier label change a heavyweight contracts release. The registry also gives U6 ML training a clean target schema and gives U4 the frontend a list to render filters from.

[Answer]: E (recommended)

---

## Q6 — Job idempotency keys

If a worker restarts mid-job and Redis re-delivers the message, how do we prevent duplicate writes via U1's `/internal/*` endpoints?

- **A.** Each job carries an `idempotency_key: UUID`; U1's internal endpoints dedupe by key with a short TTL.
- **B.** Use the natural key (`recipe_id` + `attempt_number`) as the idempotency key.
- **C.** No idempotency in contracts; rely on database-level constraints (unique on `recipe_id` for extraction results).
- **D.** Both A and the at-least-once delivery semantics documented in the contract.

**Recommendation**: **D** — the idempotency key in the contract is cheap to add now and very expensive to retrofit later, and writing the at-least-once expectation into the schema docs prevents anyone from assuming exactly-once.

[Answer]: D (recommended)

---

## Q7 — Wire-format naming convention

What's the on-the-wire field naming for JSON payloads?

- **A.** Pure `snake_case` (Python convention); frontend converts.
- **B.** Pure `camelCase` on the wire (JS convention); Pydantic uses `alias_generator=to_camel`.
- **C.** `snake_case` on the wire for queue jobs (Python ↔ Python); `camelCase` on the wire for the public REST API consumed by Angular.
- **D.** Everything `snake_case` — let the frontend deal with it.

**Recommendation**: **C** — neither Python nor TypeScript fights its own convention. One `alias_generator` flag on the public-API Pydantic models, nothing on the queue-job models.

[Answer]: C (recommended)

---

## Q8 — Shared error-shape contract

When U1's `/internal/*` endpoints (or its public endpoints) reject a request — validation, version mismatch, idempotency conflict, auth failure — what shape does the error take?

**Important caveat**: a "shared error shape" only delivers value if **every** error path produces it. FastAPI's defaults emit at least three different shapes:
- `RequestValidationError` (422) → `{"detail": [{"loc": ..., "msg": ..., "type": ...}]}`
- `HTTPException(status_code=...)` → `{"detail": "..."}`
- Unhandled exceptions (500) → `{"detail": "Internal Server Error"}`

If we don't override these, clients and workers still have to handle multiple incompatible shapes and the contract isn't really shared.

- **A.** Free-form `{"detail": "..."}` (FastAPI default); no shared schema.
- **B.** Shared `ErrorResponse` Pydantic model in U0, but rely on FastAPI defaults for validation/exception errors. *(Risk: contract is technically shared but practically not.)*
- **C.** RFC 7807 Problem Details (`type`, `title`, `status`, `detail`, `instance`).
- **D.** Shared `ErrorResponse` for internal API; FastAPI default for public API.
- **E.** Shared `ErrorResponse(code: str, message: str, details: dict | None, request_id: str)` in U0 **AND** U1 must register custom exception handlers (`RequestValidationError`, `HTTPException`, generic `Exception`) that convert every error path into this shape. The OpenAPI spec declares this shape as the response model for every error status code on every endpoint. PBT-04: "every error response on every endpoint round-trips through `ErrorResponse`" enforces it in tests.

**Recommendation (revised)**: **E** — the shape is only as useful as the discipline that produces it. Custom handlers are the cheap part; remembering to add them is the part that goes wrong in practice, so we make it part of U1's stage gate (`business-rules.md` for U1 will require these handlers). PBT-04 gives us automated enforcement.

[Answer]: E (recommended)

---

## Q9 — Quantity / unit representation in `ExtractedRecipe.ingredients`

How do we represent "200g flour" or "2 large onions" in the extracted ingredient list?

- **A.** Plain `str` per ingredient line ("200g flour"); parsing happens later if at all.
- **B.** Structured `Ingredient(name: str, quantity: float | None, unit: str | None, raw: str)` with `raw` always preserved.
- **C.** Structured fully-normalised `Ingredient(name, quantity_grams, unit_canonical)` — convert at extraction time.
- **D.** `Union[str, Ingredient]` — workers emit structured when confident, string when not.

**Recommendation**: **B** — gives the meal-plan agent (U3) and shopping-list aggregator a real shot at unit-normalisation, while preserving the raw string so we never lose what Nonna actually wrote. Avoids the lossy normalisation in C and the messy union in D.

[Answer]: B (recommended)

---

## Q10 — Pydantic v1 vs v2

- **A.** Pydantic v2 (current major; faster, better typing, `model_config` style).
- **B.** Pydantic v1 (older but more stable ecosystem).

**Recommendation**: **A** — current major, better tooling, faster, and the FastAPI ecosystem is fully on v2 in 2026. No reason to start a new project on v1.

[Answer]: A (recommended)

---

## Notes

- This plan ONLY covers the schema/contract layer. NFR concerns (latency budgets, versioning SLAs, schema-evolution PBT properties) belong to U0's NFR Requirements stage and are not asked here.
- After answers are received, ambiguities (vague answers, contradictions) will be raised in a follow-up clarification file before any artefacts are generated.
