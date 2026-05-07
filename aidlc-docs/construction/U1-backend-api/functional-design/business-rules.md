# U1 Backend API — Business Rules

U1 is the runtime enforcement point for several U0-owned rules and the sole authority on rules that belong to its own domain (auth, state machine, delete semantics, pagination, etc.). This document defines **what must be true** at every boundary and in every state.

Rule IDs follow `BR-<area>-<n>`:
- `ARCH` — fundamental architectural constraints (worker write policy)
- `MIRROR` — U0-owned rules enforced at U1's runtime boundary
- `AUTH` — JWT issuance, validation, and role-based access
- `STATUS` — `ProcessingStatus` state machine and `reprocessing_count`
- `DEL` — soft-delete semantics
- `UPLOAD` — file upload validation
- `BROWSE` — browse, filter, and FTS search
- `PAGE` — pagination conventions
- `INV` — invitation and registration flow
- `EMB` — embedding storage and query
- `IDEM` — idempotency enforcement (U0 BR-ERR-04 enforcement point)
- `APPROVE` — pre-approval validation gate
- `MEAL` — meal plan lifecycle
- `FAV` — favourites

Each rule states **what** must hold, **where it is enforced**, and **why**.

---

## ARCH — Architectural constraints

### BR-ARCH-01 — Workers never write directly to the database
**What**: U2 and U3 MUST NOT hold a direct database connection or issue any write query (INSERT, UPDATE, DELETE) to any table. All state changes — status transitions, result persistence, embedding storage — MUST flow through U1's `/internal/*` callback endpoints. Workers MAY hold a read-only Postgres connection (U3 reads approved recipes and embeddings for RAG via pgvector queries).
**Enforced by**: Code review stage gate; no Postgres write credentials provided in U2/U3 container environment (U5 `docker-compose.yml` provides only a read-only DSN to U2/U3); U1 is the only service with the read-write DSN.
**Why**: U1 is the sole database writer (application design decision). Allowing workers to bypass U1's business logic (state machine, idempotency guard, audit logging) would produce inconsistent state without audit trail.

---

## MIRROR — U0-owned rules enforced at U1 runtime

### BR-MIRROR-01 (U0 BR-ERR-01) — Every error response is `ErrorResponse`
**What**: Every non-2xx HTTP response on every U1 endpoint (public AND `/internal/*`) MUST have a body that validates as `ErrorResponse`.
**Enforced by**: FastAPI custom exception handlers for `RequestValidationError`, `HTTPException`, and unhandled `Exception`, all converting to `ErrorResponse`. PBT-04 asserts this property.
**Why**: Clients and the admin UI rely on a single parseable error shape.

### BR-MIRROR-02 (U0 BR-ERR-02) — `ErrorCode → HTTP status` mapping is fixed
**What**: U1 MUST NOT use an `ErrorCode` with a different HTTP status than the mapping in `ERROR_CODE_STATUS_MAP`.
**Enforced by**: Exception handlers use `ERROR_CODE_STATUS_MAP` from `shared_contracts` directly; no local copy. PBT-05.

### BR-MIRROR-03 (U0 BR-ERR-03) — `request_id` always present
**What**: `ErrorResponse.request_id` is the value of `X-Request-ID` on the inbound request, or a fresh UUID if absent.
**Enforced by**: Request-ID middleware that runs before all exception handlers.

### BR-MIRROR-04 (U0 BR-ERR-04) — Idempotency conflict handling
**What**: Any `/internal/*` callback whose `idempotency_key` was already processed returns `409 IDEMPOTENCY_CONFLICT` with `details.created_at` set to the original row's `created_at`.
**Enforced by**: See `BR-IDEM-01` for implementation details.

### BR-MIRROR-05 (U0 BR-PUB-03) — `meta` envelope on public responses
**What**: Every public endpoint response is wrapped in `PublicResponse[T]` with `meta.schema_version`, `meta.request_id`, `meta.generated_at`.
**Enforced by**: Response-envelope middleware applied to all `/api/*` routes. PBT-06.

### BR-MIRROR-06 (U0 BR-JOB-03) — `correlation_id` in every log line
**What**: Every log line emitted while processing a job (from job receipt through callback processing) MUST carry `correlation_id` from the originating job payload.
**Enforced by**: Logging middleware that reads `correlation_id` from the current job context and injects it into structlog context.

### BR-MIRROR-07 (U0 BR-REC-01) — `Recipe` constructed only in C-06 Review Workflow
**What**: The U0 `Recipe` Pydantic model MUST only be instantiated inside C-06 Review Workflow (the admin approval path). No other component may call `Recipe(...)`.
**Enforced by**: Code review stage gate; import linting (no `from shared_contracts.public.recipe import Recipe` outside `backend_api/components/review_workflow/`).

### BR-MIRROR-08 (U0 X-NFRD-01) — Body-size constant from `shared_contracts`
**What**: U1's body-size middleware reads `MAX_PAYLOAD_BYTES` from `shared_contracts` directly. No local constant or override.
**Enforced by**: Code review; linting rule that flags any `MAX_PAYLOAD_BYTES` definition outside `shared_contracts`.

---

## AUTH — Authentication and authorisation

### BR-AUTH-01 — JWT algorithm and payload
**What**: Access JWTs are signed with HS256 using the `JWT_SECRET_KEY` env var. The payload MUST include: `sub` (user_id as string), `role` (UserRole value), `iat` (issued-at epoch), `exp` (expires-at epoch = iat + 28800 seconds = 8 hours).
**Enforced by**: C-01 Auth token issuance code; property test round-trips a generated token through decode.
**Why**: Q1:A — access-only tokens, 8-hour window, no refresh infrastructure.

### BR-AUTH-02 — Password hashing
**What**: Passwords MUST be hashed with Argon2id before storage. Plaintext passwords MUST NOT be logged.
**Enforced by**: `passlib[argon2]` wrapper; lint rule blocking any log call that references a `password` variable.
**Why**: Minimum security baseline for stored credentials.

### BR-AUTH-03 — All public endpoints require valid JWT
**What**: Every `/api/*` endpoint (except `/api/auth/login` and `/api/register`) requires a valid JWT in the `Authorization: Bearer <token>` header. Missing or expired tokens → `401 UNAUTHORIZED`.
**Enforced by**: FastAPI dependency `get_current_user` injected at router level.

### BR-AUTH-04 — Internal endpoints require `X-Internal-Token`
**What**: Every `/internal/*` endpoint rejects requests missing a matching `X-Internal-Token` header with `403 FORBIDDEN`. The expected token is read from `INTERNAL_TOKEN` env var.
**Enforced by**: FastAPI dependency `require_internal_token` injected on the internal router.
**Why**: U5 NFR design DP-U5-SEC-01; workers communicate over Compose internal network with this header.

### BR-AUTH-05 — ADMIN-only routes enforce role
**What**: Endpoints tagged ADMIN-only MUST return `403 FORBIDDEN` if the authenticated user's `role` is not `ADMIN`.
**Enforced by**: FastAPI dependency `require_admin` injected on admin routes.

---

## STATUS — ProcessingStatus state machine (Q2:C)

### BR-STATUS-01 — Valid transitions for recipes
**What**: The only valid `processing_status` transitions for a recipe row are:

```
PENDING         --> IN_PROGRESS     (worker calls POST /internal/recipes/{id}/start)
IN_PROGRESS     --> AWAITING_REVIEW (worker calls POST /internal/recipes/{id}/extraction-result)
IN_PROGRESS     --> FAILED          (worker calls POST /internal/recipes/{id}/failure)
AWAITING_REVIEW --> APPROVED        (admin approves; passes BR-APPROVE-01)
AWAITING_REVIEW --> REJECTED        (admin rejects)
REJECTED        --> PENDING         (admin triggers re-process; increments reprocessing_count)
FAILED          --> PENDING         (admin triggers re-process; increments reprocessing_count)
```

Any other transition (including `PENDING → AWAITING_REVIEW`) MUST raise `422 VALIDATION_ERROR` with a message identifying the invalid transition. Workers MUST call `/start` before posting any result — skipping `/start` means the recipe is still `PENDING` and the result callback will be rejected.
**Enforced by**: `StatusMachine.transition(from_status, to_status)` called before every DB update; transition table is an immutable constant.
**Why**: Strict state machine; the `/start` call is the point of observability for "job is actively running." Without it, a long-running extraction is invisible — the recipe stays PENDING until the result arrives.

### BR-STATUS-02 — `reprocessing_count` is incremented atomically
**What**: When a recipe transitions from `REJECTED` or `FAILED` → `PENDING`, the `reprocessing_count` column is incremented by exactly 1 in the same `UPDATE` statement that changes `processing_status`. No separate update call.
**Enforced by**: Repository method `reprocess_recipe()` uses a single `UPDATE recipes SET processing_status='PENDING', reprocessing_count=reprocessing_count+1, review_status=NULL WHERE recipe_id=:id AND processing_status IN ('REJECTED','FAILED')`.
**Why**: Q2:C — reprocessing_count is the visibility mechanism for repeated failures; an atomic increment prevents count skew on concurrent re-process attempts.

### BR-STATUS-03 — `review_status` resets on re-process
**What**: When a recipe re-enters `PENDING` (via re-process), `review_status` MUST be set to `NULL`. A recipe back in `PENDING` has no review state.
**Enforced by**: `reprocess_recipe()` repository method sets `review_status = NULL` atomically.

### BR-STATUS-04 — `review_status` is only populated in `AWAITING_REVIEW`
**What**: U1 MUST NOT set `review_status` on rows whose `processing_status` is not `AWAITING_REVIEW`. An admin opening a recipe in any other state MUST NOT update `review_status`.
**Enforced by**: Service layer guard before any `review_status` update.

### BR-STATUS-05 — Re-process enqueues a new `ExtractionJob`
**What**: Every re-process action generates a new `ExtractionJob` with a fresh `job_id` but the same `recipe_id`. `attempt` starts at 1.
**Enforced by**: C-06 Review Workflow post-transition logic.

### BR-STATUS-06 — `MealPlan.processing_status` transitions
**What**: Meal plan status uses a simplified machine:
```
PENDING --> IN_PROGRESS  (U3 worker calls POST /internal/meal-plans/{id}/start)
IN_PROGRESS --> APPROVED (MealPlanResult callback arrives)
IN_PROGRESS --> FAILED   (JobFailure callback arrives)
```
There is no re-process or review step for meal plans.
**Enforced by**: `MealPlanStatusMachine.transition()`.

### BR-STATUS-07 — `/start` endpoint behavior per current state
**What**: The `/start` endpoint for both recipes and meal plans returns a response based on the resource's *current* `processing_status` at the time the call arrives:

| Current status | `/start` response | Effect |
|---|---|---|
| `PENDING` | `200 OK` | Transitions to `IN_PROGRESS`; normal path |
| `IN_PROGRESS` | `200 OK` | No-op; idempotent duplicate start (e.g., worker restart before result posted) |
| `AWAITING_REVIEW` | `422 VALIDATION_ERROR` | Recipe has already been processed; worker is late or confused |
| `APPROVED` | `422 VALIDATION_ERROR` | Terminal; resource is complete |
| `REJECTED` | `422 VALIDATION_ERROR` | Terminal; resource has been rejected |
| `FAILED` | `422 VALIDATION_ERROR` | Terminal; resource has failed |

The `422` responses carry `code = VALIDATION_ERROR`, `details = {"current_status": "<status>", "reason": "resource is not in a startable state"}`.

**Why**: Duplicate `IN_PROGRESS` starts (200 no-op) handle the case where a worker restarts mid-job and re-calls `/start` before posting the result — this is safe because IN_PROGRESS is already the correct state. Any state beyond `IN_PROGRESS` means a different job is responsible for this resource, so a 422 is the appropriate signal for the worker to drop the job and log the anomaly.
**Enforced by**: `/start` handler checks current status via `SELECT processing_status FROM recipes/meal_plans WHERE id=:id FOR UPDATE`, then applies the table above before any state change.

---

## DEL — Soft-delete semantics (Q8:C)

### BR-DEL-01 — Soft-delete is ADMIN-only
**What**: Only an ADMIN may soft-delete a recipe via `DELETE /api/recipes/{id}`. The action sets `deleted_at = NOW()` and logs to `audit_log` with action `'soft_deleted'`. It does NOT change `processing_status`.
**Enforced by**: `require_admin` dependency + repository `soft_delete_recipe()`.

### BR-DEL-02 — Soft-deleted recipes are excluded from all public endpoints
**What**: Every query through `RecipeQueryBuilder` MUST add `WHERE deleted_at IS NULL`. No soft-deleted recipe may appear in `/api/recipes`, `/api/search`, `/api/favourites`, or recipe detail endpoints for non-admin users.
**Enforced by**: `RecipeQueryBuilder.base()` unconditionally adds this clause.

### BR-DEL-03 — Admin review queue excludes soft-deleted recipes
**What**: The AWAITING_REVIEW list also filters `WHERE deleted_at IS NULL`. A soft-deleted recipe pending review no longer appears in the queue.
**Enforced by**: Review queue query uses `RecipeQueryBuilder` (inherits base clause).

### BR-DEL-04 — Restore is ADMIN-only
**What**: `POST /api/recipes/{id}/restore` sets `deleted_at = NULL`. The recipe becomes visible again in its current `processing_status`. Logs to `audit_log` with action `'restored'`.
**Enforced by**: `require_admin` dependency + repository `restore_recipe()`.

### BR-DEL-05 — Soft-deleted recipes are still returned to ADMIN in direct GET
**What**: An ADMIN requesting `GET /api/recipes/{id}` for a soft-deleted recipe MUST see the record (so admin can confirm the deletion before restore or investigate). Viewers get `404 NOT_FOUND` for soft-deleted recipes.
**Enforced by**: Service layer role check before applying `deleted_at` filter on single-resource fetch.

---

## UPLOAD — File upload validation

### BR-UPLOAD-01 — Accepted MIME types
**What**: Each file in a multipart upload MUST have a `Content-Type` in the set `{image/jpeg, image/png, image/webp, application/pdf}`. Files with any other type MUST be rejected with `422 VALIDATION_ERROR` before any file is written to storage.
**Enforced by**: C-05 Upload & Ingestion validates MIME types for all uploaded files before persisting any. FastAPI `UploadFile.content_type` is checked against the allowlist.
**Why**: The requirements include scanned physical recipes, which may be photographed (JPEG/PNG/WebP) or scanned as PDFs. The OCR pipeline (C-12) handles PDF-to-image conversion internally before Tesseract.

### BR-UPLOAD-02 — At least one file required
**What**: A multipart upload with zero files MUST be rejected with `422 VALIDATION_ERROR`.
**Enforced by**: C-05 checks `len(scan_files) >= 1` before processing.
**Why**: An extraction job with no source material is a producer bug (mirrors U0 BR-JOB-05).

---

## BROWSE — Browse, filter, and FTS search

### BR-BROWSE-01 — Public browse returns APPROVED, non-deleted recipes only
**What**: `/api/recipes` returns only rows where `processing_status = 'APPROVED' AND deleted_at IS NULL`.
**Enforced by**: `RecipeQueryBuilder.base()` partial index `idx_recipes_approved_public`.

### BR-BROWSE-02 — Label filters are AND-ed across dimensions, OR-ed within
**What**: A request `?cuisine=italian&cuisine=french&dietary=vegetarian` means: `(cuisine contains 'italian' OR 'french') AND (dietary contains 'vegetarian')`. Filters across different dimensions are AND-ed; multiple values within the same dimension are OR-ed.
**Enforced by**: `RecipeQueryBuilder.apply_filters()` builds `jsonb @> ANY(ARRAY[...])` clauses per dimension joined by `AND`.

### BR-BROWSE-03 — `nonna_only` filter
**What**: When `nonna_only=true`, the query adds `WHERE is_nonna_recipe = TRUE`.
**Enforced by**: `RecipeQueryBuilder.apply_filters()`.

### BR-BROWSE-04 — FTS requires `q` on `/api/search`
**What**: `GET /api/search` MUST reject requests where `q` is absent or empty after stripping. Returns `422 VALIDATION_ERROR`.
**Enforced by**: `RecipeSearchParams` Pydantic validator `q: str` (no default, non-empty).

### BR-BROWSE-05 — FTS uses the trigger-maintained `search_vector` column
**What**: FTS queries MUST use `recipes.search_vector @@ plainto_tsquery('english', :q)` and order by `ts_rank_cd(recipes.search_vector, plainto_tsquery('english', :q)) DESC`. `search_vector` covers title (weight A), description (B), ingredient names and raw lines (C), and instruction steps (D). Non-FTS browse is ordered by `created_at DESC`.
**Enforced by**: `RecipeQueryBuilder.apply_fts()` references `recipes.search_vector` directly; the trigger `trig_recipe_search_vector` keeps the column current on every INSERT/UPDATE.
**Why**: A functional index over `to_tsvector(title || description)` only covers two fields. A trigger-maintained column allows including JSONB-derived text (ingredients, instructions) that cannot be safely extracted in a PostgreSQL expression index without subqueries.

### BR-BROWSE-06 — `is_favourited` via LEFT JOIN (Q6:A)
**What**: Both browse and search queries MUST include a `LEFT JOIN favourites ON favourites.recipe_id = recipes.recipe_id AND favourites.user_id = :current_user_id` to populate `is_favourited`. The JOIN is part of `RecipeQueryBuilder.base()`.
**Enforced by**: `RecipeQueryBuilder.base()` always includes this JOIN (current_user_id passed explicitly; required by the dependency).

---

## PAGE — Pagination conventions (Q4:A)

### BR-PAGE-01 — Offset-based, 1-indexed pages
**What**: All list endpoints use `page` (integer ≥ 1, default 1) and `page_size` (integer ≥ 1, ≤ 100, default 20). Database offset = `(page - 1) * page_size`.
**Enforced by**: `RecipeBrowseParams` Pydantic constraints; `RecipeQueryBuilder.apply_pagination()`.

### BR-PAGE-02 — Response includes pagination metadata
**What**: Every paginated response MUST be wrapped in `PaginatedResponse[T]` carrying `total_count`, `page`, `page_size`, and `total_pages = ceil(total_count / page_size)`.
**Enforced by**: `PaginatedResponse` constructor called by all list service methods.

### BR-PAGE-03 — Out-of-range page returns empty items, not 404
**What**: Requesting page 99 of a 3-page result set returns `{items: [], total_count: 47, page: 99, page_size: 20, total_pages: 3}` — not an error.
**Enforced by**: Service layer does not validate page against total_pages before querying; empty result is a valid DB response.

---

## INV — Invitation and registration (Q5:A)

### BR-INV-01 — Token generation
**What**: Invitation tokens are 32-byte random values encoded as 64-character lowercase hex. Generated via `secrets.token_hex(32)`.
**Enforced by**: `InvitationService.create_invitation()`.

### BR-INV-07 — Invitation is tied to an email address
**What**: Admin MUST supply the intended recipient's email address when creating an invitation (`InvitationCreateRequest.email`). The email is stored on the `invitations` row. During registration, U1 reads the email from the invitation — the registering user MUST NOT supply it. The new `users` row gets `email = invitation.email`.
**Enforced by**: `UserService.register()` takes `email` from the invitation row, not from the `RegisterRequest`.
**Why**: Admin controls who can join. If the token is forwarded to the wrong person, the resulting account is still tied to the email the admin intended — providing an audit trail and enabling admin to investigate.

### BR-INV-02 — Token expiry
**What**: A token is rejected if `NOW() > expires_at`. Default TTL is 7 days. Admin may set 1–30 days via `expires_in_days`.
**Enforced by**: `InvitationService.validate_token()` checks `expires_at` before allowing registration.

### BR-INV-03 — Token is single-use
**What**: A token is rejected if `used_by_user_id IS NOT NULL`.
**Enforced by**: `InvitationService.validate_token()` checks `used_by_user_id`; `register_user()` sets it atomically.

### BR-INV-04 — New users receive VIEWER role
**What**: Every user created via the registration flow receives `role = 'VIEWER'`. ADMIN role can only be set by direct database access (no API path).
**Enforced by**: `UserService.register()` hardcodes `role = UserRole.VIEWER`.

### BR-INV-05 — Username constraints
**What**: Usernames MUST match `^[a-zA-Z0-9_]{3,50}$`. Registration rejects non-conforming usernames with `422 VALIDATION_ERROR`.
**Enforced by**: `RegisterRequest` Pydantic validator.

### BR-INV-06 — Password minimum length
**What**: Passwords MUST be at least 8 characters. No other complexity rules at MVP.
**Enforced by**: `RegisterRequest` Pydantic `min_length=8` constraint.

---

## EMB — Embedding storage and retrieval (Q7:B)

### BR-EMB-00 — Embedding dimension is fixed at 768
**What**: The embedding vector dimension `EMBEDDING_DIM = 768` is a compile-time constant defined in `shared_contracts`. U1 validates `len(EmbeddingResult.embedding) == EMBEDDING_DIM` before inserting into `recipe_embeddings`. U2 MUST produce 768-dimensional vectors. A dimension change requires a database migration (ALTER TABLE recipe_embeddings, rebuild ivfflat index) and a coordinated U0 + U2 + U1 release.
**Enforced by**: U1 embedding handler validator; `shared_contracts.EMBEDDING_DIM` imported by both U1 and U2.
**Why**: `VECTOR(768)` is hardcoded in the DDL. Inserting a 384-dim vector into a `VECTOR(768)` column fails at the DB level; catching it at the application layer gives a clearer error message.

### BR-EMB-01 — Embeddings are post-approval
**What**: U1 MUST NOT store an embedding for a recipe that has not yet reached `APPROVED` status. The embedding refresh job (see domain-entities.md Section 4.2) is enqueued only after a successful approval transition.
**Enforced by**: C-06 Review Workflow approval path; C-03 Recipe component does not accept embedding writes outside this path.

### BR-EMB-02 — New embedding row per re-approval
**What**: Every time a recipe is re-processed and re-approved, a new row is INSERTED into `recipe_embeddings`. The old row(s) are retained for history (model version lineage).
**Enforced by**: `EmbeddingService.store_embedding()` always INSERTs; never UPSERTs or updates existing rows.

### BR-EMB-03 — RAG queries use the most recent embedding
**What**: When U3 queries pgvector for candidate recipes, it uses the most recent embedding per recipe. U1 exposes this as a view or query convention; U3 reads via its own pgvector query using `DISTINCT ON (recipe_id) ORDER BY recipe_id, created_at DESC`.
**Enforced by**: Documentation in U3 functional design; U1 does not materialise a "current embedding" column.
**Why**: Q7:B — separate table is chosen precisely to allow multiple versions; the convention for "current" must be explicit.

### BR-EMB-04 — Idempotency on embedding callbacks
**What**: `/internal/recipes/{id}/embedding` applies the same idempotency check as extraction callbacks: `idempotency_key` is checked in `job_results` before inserting a new embedding row.
**Enforced by**: `EmbeddingCallbackHandler` uses the same `IdempotencyMiddleware` pattern as other internal endpoints.

---

## IDEM — Idempotency enforcement (Q10:A)

### BR-IDEM-01 — Check-then-insert in one transaction
**What**: For every `/internal/*` result or failure callback, U1 MUST:
1. `SELECT FROM job_results WHERE idempotency_key = :key FOR UPDATE` (advisory lock on the row).
2. If found → return `409 IDEMPOTENCY_CONFLICT` with `details = {"created_at": str(row.created_at)}`. Do NOT re-process.
3. If not found → process the callback; `INSERT INTO job_results (idempotency_key, target_id, callback_type, response_hash, ...)` in the same transaction; commit.

`callback_type` values used per endpoint:
- `POST /internal/recipes/{id}/extraction-result` → `'extraction_result'`
- `POST /internal/recipes/{id}/failure` → `'extraction_failure'`
- `POST /internal/recipes/{id}/embedding` → `'embedding_result'`
- `POST /internal/meal-plans/{id}/result` → `'meal_plan_result'`
- `POST /internal/meal-plans/{id}/failure` → `'meal_plan_failure'`

The `/start` endpoints do NOT use `job_results` (they carry no `idempotency_key`; their behavior is governed by BR-STATUS-07 rather than idempotency deduplication).

Steps 1–3 execute within a single DB transaction to prevent race conditions on concurrent duplicate delivery.
**Enforced by**: `IdempotencyGuard` service shared by all internal result/failure handlers.

### BR-IDEM-02 — Workers treat 409 as success
**What**: U2 and U3 MUST log the 409 response and drop the duplicate without re-queuing. This rule is documented here for U1's testing surface (PBT-IDEM-01 simulates a duplicate delivery and asserts the 409 + no side effects).
**Enforced by**: Stage gate on U2/U3 worker code.

---

## APPROVE — Pre-approval validation gate

### BR-APPROVE-01 — Required fields before approval
**What**: Before transitioning a recipe to `APPROVED`, U1 MUST verify all of the following are satisfied on the current recipe row:
1. `title IS NOT NULL AND trim(title) != ''`
2. `ingredients IS NOT NULL AND json_array_length(ingredients) >= 1`
3. `instructions IS NOT NULL AND json_array_length(instructions) >= 1`

If any check fails, return `409` with `code = VALIDATION_ERROR` and `details` listing each failing field.
**Enforced by**: `ReviewWorkflowService.approve()` runs these checks before calling `StatusMachine.transition()`.
**Why**: BR-REC-02..03 in U0 require these invariants on the `Recipe` Pydantic model; the DB check here ensures the DB row is valid before promoting.

### BR-APPROVE-02 — Approval sets `approved_by_user_id` and `approved_at`
**What**: The approval update MUST atomically set `approved_by_user_id = :current_user_id` and `approved_at = NOW()` alongside the `processing_status` change.
**Enforced by**: Single `UPDATE` statement in `ReviewWorkflowService.approve()`.

### BR-APPROVE-03 — Approval triggers embedding refresh job
**What**: After a successful approval DB commit, C-06 Review Workflow enqueues an `EmbeddingRefreshJob` to Redis (queue `embedding`). Failure to enqueue is logged and surfaced as a non-blocking warning — the recipe is still APPROVED.
**Enforced by**: `ReviewWorkflowService.approve()` post-commit hook.

---

## MEAL — Meal plan lifecycle

### BR-MEAL-01 — Only authenticated users can create meal plans
**What**: `POST /api/meal-plans` requires a valid JWT. Any role (ADMIN or VIEWER) may create a plan.
**Enforced by**: `get_current_user` dependency.

### BR-MEAL-02 — Users may only view their own meal plans
**What**: `GET /api/meal-plans` and `GET /api/meal-plans/{id}` filter by `user_id = :current_user_id`. ADMINs do not get a cross-user view at MVP.
**Enforced by**: `MealPlanService` query always adds `WHERE user_id = :current_user_id`.

### BR-MEAL-03 — `MealPlan` CP-Public DTO is constructed on read
**What**: U1 MUST NOT store the `MealPlan` CP-Public DTO in the database. It stores the `MealPlanPayload` (IP-Internal) from the callback. `MealPlan` is constructed at read time from `plan_data + plan_id + created_at + plan_llm_version`.
**Enforced by**: `MealPlanService.get_plan()` assembles the response; there is no `plan_data → MealPlan` persistence path.
**Why**: U0 business-logic-model.md Section 2 hop 10.

### BR-MEAL-04 — Pending plans return status without result
**What**: `GET /api/meal-plans/{id}` for a `PENDING` or `IN_PROGRESS` plan returns `{plan_id, status, created_at}` — no `days` or `shopping_list`. This is the polling response the frontend uses.
**Enforced by**: `MealPlanService.get_plan()` branches on `processing_status`.

---

## FAV — Favourites

### BR-FAV-01 — Only APPROVED, non-deleted recipes can be favourited
**What**: `POST /api/favourites` MUST verify the target recipe is `APPROVED AND deleted_at IS NULL`. Any other state returns `422 VALIDATION_ERROR` with message "Recipe is not available for favouriting."
**Enforced by**: `FavouriteService.add_favourite()` fetches recipe status before INSERT.

### BR-FAV-02 — Duplicate favourites are silently accepted
**What**: If the user has already favourited the recipe, `POST /api/favourites` returns `201` without error (INSERT … ON CONFLICT DO NOTHING).
**Enforced by**: Repository uses `INSERT INTO favourites ... ON CONFLICT DO NOTHING`.
**Why**: Idempotent UI clicks should not surface errors to the user.

### BR-FAV-03 — Removing a non-existent favourite is silently accepted
**What**: `DELETE /api/favourites/{recipe_id}` returns `204` even if no favourite row exists.
**Enforced by**: Repository `DELETE FROM favourites WHERE user_id=:uid AND recipe_id=:rid`; row count is not checked.

---

## Property-Based Test Catalogue (U1-specific)

| Property ID | Statement |
|---|---|
| **PBT-04** | For every U1 endpoint and every non-2xx status, the response body validates as `ErrorResponse`. |
| **PBT-05** | For every `ErrorCode`, the HTTP status of the response equals `ERROR_CODE_STATUS_MAP[code]`. |
| **PBT-06** | For every public DTO `T` returned by U1, the response validates as `PublicResponse[T]` with correct `meta` fields. |
| **PBT-U1-01** | For every valid `processing_status` transition pair in `StatusMachine.ALLOWED_TRANSITIONS`, `transition(from, to)` succeeds and returns `to`. For every invalid pair, it raises. |
| **PBT-U1-02** | For any sequence of approval → reprocess → approval actions, `reprocessing_count` equals the number of `reprocess` calls. |
| **PBT-U1-03** | For any recipe with `deleted_at IS NOT NULL`, `RecipeQueryBuilder.base()` never includes it in browse or search results for a VIEWER. |
| **PBT-U1-04** | For any recipe favourited by user A, `RecipeQueryBuilder.base(current_user_id=A)` returns `is_favourited = True` for that recipe, and `is_favourited = False` for all others. |
| **PBT-U1-05** | For any valid `ExtractionResult` delivered twice with the same `idempotency_key`, the second delivery returns `409 IDEMPOTENCY_CONFLICT` and the `job_results` table has exactly one row for that key. |
| **PBT-U1-06** | For any `RecipePatchRequest`, only the non-None fields are updated on the DB row; other fields are unchanged. |
| **PBT-U1-07** | For any recipe not passing BR-APPROVE-01 (missing title / empty ingredients / empty instructions), `POST /api/recipes/{id}/approve` returns `409 VALIDATION_ERROR`. |
| **PBT-U1-08** | For every `/start` call against a resource in status `AWAITING_REVIEW`, `APPROVED`, `REJECTED`, or `FAILED`, the response is `422 VALIDATION_ERROR` and the resource's `processing_status` is unchanged. For a call against `IN_PROGRESS`, the response is `200` and `processing_status` remains `IN_PROGRESS`. |
| **PBT-U1-09** | *FTS trigger coverage* — For any `RecipeOrm` inserted with realistic ingredient JSON (e.g., `[{"name": "flour", "quantity": 200, "unit": "g", "raw": "200g flour"}]`) and instruction steps, `search_vector` MUST contain tsvector lexemes derived from ingredient names, raw lines, and instruction text. Concretely: after INSERT, `to_tsvector('english', 'flour') @@ search_vector` returns true. This property is exercised using Hypothesis-generated `Ingredient` instances (drawn from `shared_contracts.testing.strategies`) to confirm the trigger is not silently skipping content when the JSONB shape varies (e.g., null quantity, null unit, empty raw). |

---

## Stage-Gate Checklist

Before U1 Code Generation proceeds:

- [ ] All mirror rules from U0 have concrete implementation plans (exception handlers, middleware).
- [ ] `StatusMachine.ALLOWED_TRANSITIONS` constant is defined and matches BR-STATUS-01.
- [ ] `/start` handler logic matches BR-STATUS-07 response table exactly.
- [ ] `RecipeQueryBuilder` contract matches BR-BROWSE-01..06 and BR-DEL-02.
- [ ] `RecipeQueryBuilder.apply_fts()` queries `search_vector` (not a computed tsvector expression).
- [ ] `IdempotencyGuard` is designed to run within a single transaction.
- [ ] BR-APPROVE-01 checks are explicit in the approval service method.
- [ ] U0 amendments (Section 4 of domain-entities.md) are flagged for U0 update before code generation.
- [ ] PBT-04..06 and PBT-U1-01..09 are listed in the code generation plan.
