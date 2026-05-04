# U0 Shared Contracts — Business Logic Model

U0 has no algorithms, no I/O, and no state. So this document does not model traditional business logic; it models **how data shapes flow** between U1, U2, U3 across the lifecycle of a recipe and a meal plan, anchored on the entities defined in `domain-entities.md` and the invariants enforced by `business-rules.md`.

The purpose of this artefact is to make the **boundary discipline** concrete — for every hop where data crosses a process boundary, exactly which model is in flight and which strictness regime applies.

---

## 1. Recipe Lifecycle (Upload → Approved Recipe)

Models in flight are labelled with their boundary class from `domain-entities.md` Section 1.

```
+----------+                                                    +-----------+
| Admin UI |                                                    | Postgres  |
+----+-----+                                                    +-----+-----+
     |                                                                ^
     | (1) PublicAPIModel: UploadRequest                              |
     v                                                                |
+----+--------------------------------------------------------+       |
| U1 Backend (FastAPI)                                        |       |
|                                                             |       |
|   in-process: UploadRequest -> store scan(s) -> create      |       |
|               Recipe row in PROCESSING_STATUS=PENDING       |       |
|                                                             |       |
|   (2) Enqueue ExtractionJob (CP-Job, schema_version="1.0",  |       |
|       extra="forbid", strict=True)                          |       |
+----+--------------------------------------------------------+       |
     |                                                                |
     | Redis "extraction" queue                                       |
     v                                                                |
+----+----------------------------------+                             |
| U2 Extraction Worker                  |                             |
|                                       |                             |
|   (3) Validate ExtractionJob          |                             |
|       (BR-BASE-03 version check;      |                             |
|        BR-JOB-* invariants)           |                             |
|                                       |                             |
|   (4) Pipeline:                       |                             |
|       OCR -> LLM extraction ->        |                             |
|       classifier -> confidence calib  |                             |
|                                       |                             |
|   Produces:                           |                             |
|     - PartialExtractedRecipe (IP)     |                             |
|     - ConfidenceReport (VO)           |                             |
|     - LabelEntry[] validated against  |                             |
|       LabelRegistry (BR-VO-02)        |                             |
|                                       |                             |
|   (5) POST /internal/recipes/{id}/    |                             |
|       extraction-result               |                             |
|       Body: ExtractionResult          |                             |
|       (CP-Callback, strict, versioned)|                             |
+----+----------------------------------+                             |
     |                                                                |
     | HTTPS, Compose internal network, internal-token auth           |
     v                                                                |
+----+--------------------------------------------------------+       |
| U1 Backend (FastAPI)                                        |       |
|                                                             |       |
|   (6) Idempotency check on idempotency_key                  |       |
|       - if seen -> 409 IDEMPOTENCY_CONFLICT (BR-ERR-04)     |       |
|       - else -> proceed                                     |       |
|                                                             |       |
|   (7) Persist: PartialExtractedRecipe + ConfidenceReport    |       |
|       attached to recipe_id; transition Recipe row to       |       |
|       PROCESSING_STATUS=AWAITING_REVIEW (BR-REC-01: do      |       |
|       NOT promote to Recipe yet) ----------------------------------> |
+----+--------------------------------------------------------+       |
     |                                                                |
     | (8) Admin opens review UI                                      |
     v                                                                |
+----+----------------------------------+                             |
| Admin UI                              |                             |
|   - displays PartialExtractedRecipe   |                             |
|   - shows ConfidenceReport per field  |                             |
|     (BR-VO-04 keys are stable)        |                             |
|   - admin edits / approves            |                             |
|                                       |                             |
|   (9) PATCH /api/recipes/{id} (camelCase wire, BR-PUB-01)           |
+----+----------------------------------+                             |
     |                                                                |
     v                                                                |
+----+--------------------------------------------------------+       |
| U1 Backend (FastAPI)                                        |       |
|                                                             |       |
|  (10) Inside C-06 Review Workflow ONLY:                     |       |
|       PartialExtractedRecipe -> Recipe (BR-REC-01..05)      |       |
|       Persist; transition to PROCESSING_STATUS=APPROVED ----------->|
|                                                             |       |
|  (11) Enqueue an embedding refresh job for U2 (off-band)    |       |
+----+--------------------------------------------------------+       |
     |                                                                |
     | (12) Public listing/search now serves                          |
     |      RecipeSummary / RecipeDetail (CP-Public, camelCase,       |
     |      wrapped in PublicResponse envelope BR-PUB-03)             |
     v                                                                |
+----+----------+                                                     |
| Viewer UI    |                                                      |
+--------------+                                                      |
```

### Boundary checkpoints

The "Strictness" column reflects BR-BASE-05 — strictness is per-field via `Strict` annotations on numeric/bool fields, not a global `model_config["strict"]`. `extra="forbid"` is uniform on every cross-process hop and detects unknown-field drift on its own.

| Hop | From → To | Model class | `extra` | Per-field `Strict` on numerics? | `schema_version`? |
|---|---|---|---|---|---|
| 2 | U1 → Redis | CP-Job (`ExtractionJob`) | `forbid` | yes (`attempt`, ...) | yes |
| 3 | Redis → U2 (consume) | CP-Job validate | `forbid` | yes | yes |
| 4 | inside U2 | IP-Internal (`PartialExtractedRecipe` etc.) | `ignore` | no (default coercion) | no |
| 5 | U2 → U1 HTTP | CP-Callback (`ExtractionResult`) | `forbid` | yes (`duration_ms`, ...) | yes |
| 7 | inside U1 (persist) | IP-Internal (`PartialExtractedRecipe`) | `ignore` | no | no |
| 9 | UI → U1 HTTP | CP-Public (`RecipePatchRequest`) | `forbid` | yes | meta envelope |
| 10 | inside U1 | IP-Internal → IP-Internal (`Recipe` constructed) | `ignore` | no | no |
| 12 | U1 → UI HTTP | CP-Public (`RecipeSummary`/`RecipeDetail`) | `forbid` | yes | meta envelope |

Drift detection (extra-field rejection) fires at every cross-process boundary. Per-field strictness fires only on the fields where coercion would mask a producer bug. In-process steps stay ergonomic.

---

## 2. Meal Plan Lifecycle (Request → Plan + Shopping List)

```
+----------+
| Viewer UI|
+----+-----+
     |
     | (1) POST /api/meal-plans (CP-Public PlanRequest, camelCase)
     v
+----+-------------------------------------+
| U1 Backend                               |
|                                          |
|  (2) Validate PlanRequest                |
|      - LabelEntry registry checks        |
|      - target_days in 1..14              |
|      - servings_per_meal in 1..12        |
|                                          |
|  (3) Create MealPlan row in              |
|      PROCESSING_STATUS=PENDING; enqueue  |
|      MealPlanJob (CP-Job, strict)        |
+----+-------------------------------------+
     |
     | Redis "meal_plan" queue
     v
+----+-------------------------------------+
| U3 Meal Plan Worker                      |
|                                          |
|  (4) Validate MealPlanJob (CP-Job)       |
|                                          |
|  (5) Read pgvector candidates (READ-ONLY)|
|      - filtered by dietary, cuisine,     |
|        excludes, embedding similarity    |
|                                          |
|  (6) Generate plan via fine-tuned LLM    |
|      (or stub model in MODEL_MODE=stub,  |
|       NEVER in production: U6 strict)    |
|                                          |
|  (7) Anti-hallucination validator:       |
|      every recipe_id in MealSlot MUST    |
|      be in the candidate set (PBT-MP-01) |
|                                          |
|  (8) Aggregate ShoppingList:             |
|      - Ingredient quantities scaled by   |
|        servings_per_meal / recipe.servings
|      - Unit-normalised per BR-VO-01      |
|      - source_recipe_ids preserved for   |
|        provenance                        |
|                                          |
|  (9) POST /internal/meal-plans/{id}/     |
|      result                              |
|      Body: MealPlanResult (CP-Callback)  |
|      whose .plan is MealPlanPayload      |
|      (IP-Internal, no aliasing) — NOT    |
|      the CP-Public MealPlan. PBT-12      |
|      enforces the boundary separation.   |
+----+-------------------------------------+
     |
     v
+----+-------------------------------------+
| U1 Backend                               |
|  (10) Idempotency check; persist        |
|       MealPlanPayload + metadata; mark   |
|       MealPlan row APPROVED. The         |
|       CP-Public MealPlan is constructed  |
|       on read at hop 11, NOT taken from  |
|       the callback wire.                 |
+----+-------------------------------------+
     |
     | (11) GET /api/meal-plans/{id}
     |      U1 builds CP-Public MealPlan from
     |      stored MealPlanPayload + metadata
     v
+----+-----+
| Viewer UI|
+----------+
```

### Boundary checkpoints

The "Strictness" column reflects per-field `Strict` annotations (BR-BASE-05), not a global config flag.

| Hop | From → To | Model class | `extra` | Per-field `Strict`? | `schema_version`? |
|---|---|---|---|---|---|
| 1 | UI → U1 | CP-Public `PlanRequest` | `forbid` | yes (`target_days`, `servings_per_meal`) | meta |
| 3 | U1 → Redis | CP-Job `MealPlanJob` | `forbid` | yes (`attempt`) | yes |
| 4 | Redis → U3 | CP-Job validate | `forbid` | yes | yes |
| 5–8 | inside U3 | IP-Internal (`MealPlanPayload`, `MealPlanDay`, `MealSlot`, `ShoppingList`, `ShoppingListItem`) | `ignore` | default coercion | no |
| 9 | U3 → U1 | CP-Callback `MealPlanResult` (wraps `MealPlanPayload`, NOT public `MealPlan`) | `forbid` | yes (`duration_ms`) | yes |
| 11 | U1 → UI | CP-Public `MealPlan` envelope (constructed on read from stored payload) | `forbid` | yes | meta |

---

## 3. Failure Path

Both lifecycles share a failure path. After the worker has exhausted its retry budget for a transient error, or has hit a terminal error, it emits a `JobFailure` callback.

```
worker (U2 or U3)
    |
    | (a) catch terminal error
    | (b) attempts == MAX_RETRIES + 1
    v
construct JobFailure (CP-Callback, strict, versioned)
  - error_code MUST be terminal (BR-CB-04)
  - target_id = recipe_id or plan_id
    |
    | POST /internal/{recipes|meal-plans}/{id}/failure
    v
U1 idempotency-checked persist
    |
    v
ProcessingStatus -> FAILED
    |
    v
Admin UI surfaces: error_code, error_message, attempts, last_attempted_at
```

If U1 rejects the callback for any reason (validation, version mismatch, idempotency conflict), the response shape is `ErrorResponse` per BR-ERR-01. The worker logs and drops on `IDEMPOTENCY_CONFLICT` (means a previous attempt landed); raises and lets the queue redeliver on `SCHEMA_VERSION_MISMATCH` (ops issue) or `INTERNAL_ERROR`.

---

## 4. Cross-cutting Flow: Schema Version Drift Detection

This is the runtime story behind Q1:E + Q2:E.

```
Producer (deploys at v1.0)        Consumer (deploys at v2.0)
        |                                  ^
        | dump model with                  |
        | schema_version="1.0"             |
        v                                  |
   bytes on the wire ----------------------+
                                           |
                                           v
                            consumer parses
                                           |
                            schema_version="1.0"
                            consumer.major == 2
                                           |
                                           v
                          mismatch -> reject
                                           |
                                           v
                  Worker:  raise -> queue redelivers
                  HTTP   :  return 409 SCHEMA_VERSION_MISMATCH
                           with ErrorResponse (BR-ERR-05)
```

The mismatch is detected **before** any business logic runs. There is no path where stale data half-loads. This is the entire point of `extra="forbid"` + `strict=True` on cross-process models.

---

## 5. Cross-cutting Flow: Idempotent Callback Delivery

Q6:D in operation.

```
worker dispatches ExtractionResult { idempotency_key: K }
        |
        | network blip / worker restart / Redis redelivery
        v
worker dispatches a SECOND ExtractionResult { idempotency_key: K }
        |
        v
U1 /internal handler:
  SELECT FROM idempotency_log WHERE key = K
    |
    +-- not present -> process; INSERT (key, recipe_id, created_at, response_hash); return 201
    |
    +-- present, response_hash matches -> return cached 201 (true retry)
    |
    +-- present, response_hash differs -> 409 IDEMPOTENCY_CONFLICT
                                          details: { original_created_at: ... }
```

The idempotency log is owned by U1 (database table). U0 only defines that `idempotency_key` is in the contract; the dedupe behaviour is U1's stage gate.

---

## 6. Component-to-Entity Map (validation)

Each U1/U2/U3 component named in the application design uses U0 entities as follows. (`R` = reads, `W` = writes the in-process value, `B` = both.)

| Component | Unit | Uses |
|---|---|---|
| C-01 Auth | U1 | `ErrorResponse (W)`, `UserRole (R)` |
| C-02 User Management | U1 | `UserRole (B)` |
| C-03 Recipe | U1 | `Recipe (B)`, `RecipeSummary (W)`, `RecipeDetail (W)` |
| C-04 Search | U1 | `RecipeSummary (W)`, `LabelEntry (R)` |
| C-05 Upload & Ingestion | U1 | `ExtractionJob (W)` |
| C-06 Review Workflow | U1 | `PartialExtractedRecipe (R)`, `Recipe (W)` (sole writer per BR-REC-01) |
| C-07 Favourites | U1 | `RecipeSummary (R)` |
| C-08 Meal Plan | U1 | `MealPlanJob (W)`, `MealPlan (B)`, `PlanRequest (R)` |
| C-09 Storage | U1 | scan paths used by `ExtractionJob` (R) |
| C-10 Audit & Logging | U1 | every cross-process model (R, for log fields); `correlation_id` propagation |
| C-11 Job Consumer | U2 | `ExtractionJob (R)`, `JobFailure (W)` |
| C-12 OCR | U2 | (no U0 types directly — produces text fed into C-13) |
| C-13 Extraction LLM Client | U2 | `PartialExtractedRecipe (W)` |
| C-14 Classification | U2 | `LabelEntry (W)`, `LabelRegistry (R)` |
| C-15 Confidence Calibrator | U2 | `ConfidenceReport (W)` |
| C-16 Embedding | U2 | (no U0 types — emits floats to pgvector) |
| C-17 Plan Job Consumer | U3 | `MealPlanJob (R)`, `JobFailure (W)` |
| C-18 RAG Retriever | U3 | `LabelEntry (R)`, `RecipeSummary (R, internal projection)` |
| C-19 Plan Generator LLM Client | U3 | `MealPlan (W)`, `MealPlanDay`, `MealSlot` |
| C-20 Shopping List Aggregator | U3 | `Ingredient (R)`, `ShoppingList (W)` |

All 20 backend/worker components are accounted for. (Frontend components C-21..C-29 consume CP-Public DTOs only; mapped in U4's functional design.)

---

## 7. Lifecycle State Map (single picture)

```
Recipe.processing_status:

    PENDING --(worker consumes)--> IN_PROGRESS
                                       |
                        +--------------+--------------+
                        |              |              |
                  (extract ok)   (terminal err)  (retry exhausted)
                        |              |              |
                        v              v              v
                AWAITING_REVIEW       FAILED         FAILED
                        |
            +-----------+-----------+
            |                       |
       (admin approves)       (admin rejects)
            |                       |
            v                       v
        APPROVED                REJECTED


MealPlan.processing_status:

    PENDING --(worker consumes)--> IN_PROGRESS
                                       |
                                +------+------+
                                |             |
                          (plan ok)      (terminal err)
                                |             |
                                v             v
                            APPROVED       FAILED
```

States are defined by the `ProcessingStatus` enum in `domain-entities.md` Section 2. All transitions originate in U1 (sole DB writer). Workers can request transitions only via `/internal/*` callbacks.

---

## 8. Where the Logic Actually Lives

Reaffirming the contract package's narrow scope:

- **U0 contributes**: shapes, invariants, version envelope, registry validation, error response shape, label entry semantics, idempotency key field, confidence-level derivation function, the boundary-classification base classes that wire the strictness regime.
- **U0 does not contribute**: persistence, network, retry policy, calibration math, RAG retrieval, model loading, route handlers, exception handlers, request-id middleware. Those are U1/U2/U3 stage gates that *consume* U0.

### Authority vs enforcement

Several rules in `business-rules.md` (BR-ERR-01..05, BR-PUB-03, BR-JOB-03, BR-CB-01, BR-CB-04, BR-REC-01, BR-CONF-01, BR-REG-03) are stated authoritatively in U0 but **enforced** in the consumer unit's runtime — U0 cannot, by itself, prove that every U1 endpoint emits `ErrorResponse` or that no `Recipe` import exists in worker code. See `domain-entities.md` Section 12 ("Rules Owned by U0 but Enforced Outside U0") and `business-rules.md` ("Rules with External Enforcement Points") for the full mapping. The consumer units are required to mirror these rules in their own design docs and test suites at their Functional Design stages.

`business-logic-model.md` exists to make that delegation visible, not to relitigate it.
