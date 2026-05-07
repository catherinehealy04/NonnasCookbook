# U1 Backend API — Functional Design Plan

**Unit**: U1 Backend API (`backend-api/`)
**Stage**: Functional Design
**Components**: C-01 Auth, C-02 User Management, C-03 Recipe, C-04 Search, C-05 Upload & Ingestion, C-06 Review Workflow, C-07 Favourites, C-08 Meal Plan, C-09 Storage, C-10 Audit & Logging
**Primary stories**: US-02, US-03, US-05, US-07, US-08, US-09, US-12, US-13
**Supporting**: US-01 (upload endpoint), US-04 (recipe list), US-06 (detail), US-10, US-11 (meal-plan endpoints)

**Already decided** (no questions needed):
- FastAPI + async SQLAlchemy (asyncpg driver) per application design
- PostgreSQL 17 + pgvector (U5)
- U0 Pydantic contracts for all cross-process DTOs
- JWT-based auth (from requirements)
- Redis for job queue (U5)
- Internal endpoint protection via `X-Internal-Token` header (U5 NFR design)
- U1 is sole DB writer; U2/U3 POST results to `/internal/*` (unit-of-work.md)

---

## Instructions

Fill in each `[Answer]:` tag. X + description if none fit.

---

## SECTION 1 — Authentication Token Strategy

### Question 1
Should U1 issue access-only JWTs, or access + refresh tokens?

A) **Access token only** — short-lived (e.g. 8 hours). User re-logs in when it expires. Simple; no refresh endpoint, no token rotation, no revocation table. Fine for a small private family app. *(Recommended — minimal surface area for a non-public portfolio project.)*
B) **Access + refresh tokens** — short access token (15 min) + long refresh token (7 days) in `httpOnly` cookie. Silent re-auth for smooth UX; requires a `/auth/refresh` endpoint and a refresh-token revocation table in Postgres.
C) **Access token with sliding expiry** — token expiry resets on each request. Simple UX, but harder to revoke.
X) Other (please describe after [Answer]: tag below)

[Answer]: A

---

## SECTION 2 — ProcessingStatus State Machine

### Question 2
Which `ProcessingStatus` transitions should U1 enforce for the recipe review workflow?

The statuses from U0: `PENDING → IN_PROGRESS → AWAITING_REVIEW → APPROVED / REJECTED / FAILED`

A) **Strict linear machine** — only the transitions above are valid. `REJECTED` and `FAILED` are terminal; a re-process action changes the status back to `PENDING` and re-enqueues (new job, same recipe ID). `APPROVED` is terminal. *(Recommended — simple to reason about; the review queue always shows AWAITING_REVIEW only.)*
B) **Flexible re-processing** — `REJECTED` and `FAILED` can both transition back to `PENDING` (admin triggers re-process). `APPROVED` can transition back to `PENDING` (admin un-approves — rarely needed but prevents data-quality lock-in).
C) **Separate `reprocessing_count` field** tracks retries; statuses are otherwise as in A. The count is visible in the review queue to flag repeated failures.
X) Other (please describe after [Answer]: tag below)

[Answer]: C, Strict state machine plus reprocessing_count is better than A alone. You need retries/reprocessing visibility.

---

## SECTION 3 — Recipe Browse and Search

### Question 3
How should the recipe browse/filter and full-text search be structured?

A) **Single `/api/recipes` endpoint** — accepts `q` (FTS query), `cuisine`, `dietary`, `course`, `season`, `nonna_only`, `page`, `page_size`. When `q` is absent, returns the full paginated list. When `q` is present, applies FTS ranking. One endpoint for browse and search. *(Recommended — simpler client contract; consistent pagination.)*
B) **Separate `/api/recipes` (browse + filter) and `/api/search` (FTS)** — keeps concerns apart; `/api/search` can evolve independently (e.g. add vector search later without touching browse).
C) **Separate endpoints now, but same underlying query builder** — both call a shared `RecipeQueryBuilder` that composes FTS + filter predicates; only the routing differs.
X) Other (please describe after [Answer]: tag below)

[Answer]: C, a single /api/recipes?q= endpoint is simpler, but the architecture already identifies C-04 Search as its own backend component, and search ranking is explicitly something to resolve in Backend Functional Design. Keeping /api/recipes and /api/search separate while using a shared RecipeQueryBuilder is the cleanest compromise.

---

## SECTION 4 — Pagination Convention

### Question 4
Which pagination style should U1 use across all list endpoints?

A) **Offset-based** (`page` + `page_size` params; default page_size=20, max=100). Simple, familiar, easy to implement with SQLAlchemy `limit`/`offset`. Works fine for a collection of hundreds of recipes. *(Recommended — appropriate for the expected dataset size; cursor pagination adds complexity with little benefit here.)*
B) **Cursor-based** (opaque cursor token encoding the last-seen row). Stable under insertions/deletions; no "page drift." Required if the collection could grow to tens of thousands and be updated frequently.
C) **Keyset pagination** (`after_id` param). Simple version of cursor pagination using the primary key; stable under insertions but not deletions.
X) Other (please describe after [Answer]: tag below)

[Answer]: A 

---

## SECTION 5 — Invitation and User Registration Flow

### Question 5
U1 owns invite creation, and email is listed as a future capability. For MVP, how should the invitation flow work?

A) **Token in API response only** — `POST /api/invitations` returns the invite token in the JSON response. Admin copies it and shares manually (e.g. via iMessage). No email sending in MVP; the invitation URL is `{BASE_URL}/register?token={invite_token}`. *(Recommended — zero email infrastructure needed at MVP; aligns with "small family app" use case.)*
B) **SMTP email via U5** — U5 adds an SMTP container (e.g. Mailpit for local dev); U1 sends the invite email directly. More realistic UX but adds infra complexity and a new U5 container.
C) **Placeholder email service** — U1 calls a `send_email()` stub that logs the URL to stdout. Zero infra; visible in `make logs` during dev.
X) Other (please describe after [Answer]: tag below)

[Answer]: A

---

## SECTION 6 — `is_favourited` Flag on Recipe Responses

### Question 6
Should recipe list/detail responses include `is_favourited: bool` for the authenticated user?

A) **Yes, via a LEFT JOIN** — `RecipeSummary` and `RecipeDetail` include `is_favourited: bool`. Requires a `LEFT JOIN favourites ON favourites.recipe_id = recipes.id AND favourites.user_id = :current_user` in the list query. One query instead of N+1. *(Recommended — the UI needs this flag to render the heart icon; better to include it once than have the client make a separate favourites call.)*
B) **No — separate `GET /api/favourites` call** — recipe responses don't carry the flag; the client fetches the favourite list and computes membership client-side. Simpler backend query but shifts work to the client.
C) **Conditional** — include `is_favourited` only on the detail endpoint, not the list (reduce list query cost; the UI can fetch it lazily on detail open).
X) Other (please describe after [Answer]: tag below)

[Answer]: A

---

## SECTION 7 — Embedding Storage

### Question 7
U2's C-16 (Embedding) generates a vector embedding for each approved recipe. Where does it live in the database, and which component owns its storage in U1?

A) **Inline column `recipes.embedding VECTOR(768)`** — U2 sends the embedding inside the `ExtractionResult` callback (or a separate `/internal/recipes/{id}/embedding` endpoint). U1's C-03 Recipe component stores it. U3 queries it directly via pgvector. *(Recommended — single table, clean JOIN for RAG; U3 can filter on recipe fields and vector distance in one query.)*
B) **Separate `recipe_embeddings` table** — `(recipe_id FK, embedding VECTOR(768), model_version, created_at)`. Allows multiple embedding versions per recipe and makes it easy to re-embed without touching the recipes table.
C) **Decide at U1 NFR Requirements** — defer until we know the embedding model dimension. Reserve an `embedding` column in the schema but leave it nullable.
X) Other (please describe after [Answer]: tag below)

[Answer]: B, inline recipes.embedding VECTOR(768) is simple, but it locks you into one embedding dimension and one embedding version. Since this project has a real ML-training/model-versioning angle, a separate embeddings table is more future-proof.

---

## SECTION 8 — Soft Delete vs Hard Delete

### Question 8
Should recipes ever be permanently deleted from the database, or is every deletion a status change?

A) **Status-only — no hard deletes.** `REJECTED` and `FAILED` stay in the database; they are simply excluded from public browse/search queries. Admin can view them in a separate audit view if needed. *(Recommended — preserves history; avoids FK cascade surprises.)*
B) **Hard delete on explicit admin action** — a `DELETE /api/recipes/{id}` endpoint permanently removes the row. Simpler schema; smaller DB over time; requires cascades on related tables.
C) **Soft-delete column** (`deleted_at TIMESTAMPTZ NULL`) — a `DELETE` request sets `deleted_at`; all queries add `WHERE deleted_at IS NULL`. Allows undelete.
X) Other (please describe after [Answer]: tag below)

[Answer]: C, Status-only is good for REJECTED and FAILED, but admin “delete” is part of the broader access-control story. Soft delete gives you deletion semantics without permanently losing history.

---

## SECTION 9 — Meal Plan Endpoint Design

### Question 9
U1 owns the meal-plan request endpoint and the result callback from U3. What is the minimal public API surface for meal plans at MVP?

A) **Three endpoints**: `POST /api/meal-plans` (enqueue job, return `{plan_id, status: pending}`), `GET /api/meal-plans/{id}` (poll status + return result when ready), `GET /api/meal-plans` (list user's past plans). No WebSocket or SSE at MVP — client polls. *(Recommended — simplest async pattern; polling is fine for a plan generation that takes 5–30 s.)*
B) **Same three endpoints + Server-Sent Events** — `GET /api/meal-plans/{id}/stream` pushes status updates. Better UX but requires an SSE handler and CORS configuration.
C) **Two endpoints only**: `POST` (enqueue) and `GET /{id}` (result). No list endpoint for MVP.
X) Other (please describe after [Answer]: tag below)

[Answer]: A

---

## SECTION 10 — Internal Callback Result Handling

### Question 10
When U2/U3 POST results to `/internal/recipes/{id}/extraction-result` and `/internal/meal-plans/{id}/result`, what happens in U1 on idempotency conflict (duplicate delivery)?

U0 BR-ERR-04 defines: if `idempotency_key` has already been processed, U1 returns `409 IDEMPOTENCY_CONFLICT` with the original `created_at` in `details`.

A) **Log and return 409 immediately** — U1 checks `idempotency_key` in a `job_results` table before processing. If found, return `409` with `details.created_at`. The worker logs the 409 and drops the duplicate. *(Recommended — matches U0 BR-ERR-04 exactly; no re-processing.)*
B) **Idempotent upsert** — U1 re-applies the result if the idempotency_key matches. Simpler worker code (no need to handle 409) but risks overwriting a manual admin edit.
C) **Delegate to application-level lock** — use a Postgres advisory lock keyed on `idempotency_key` to serialize concurrent callbacks. Prevents race conditions on high-load queues; overkill for a single-worker dev setup.
X) Other (please describe after [Answer]: tag below)

[Answer]: A

---

## Next Steps

Once all answers are filled in, I will:
1. [x] Validate for contradictions
2. [x] Generate:
   - [x] `aidlc-docs/construction/U1-backend-api/functional-design/domain-entities.md`
   - [x] `aidlc-docs/construction/U1-backend-api/functional-design/business-rules.md`
   - [x] `aidlc-docs/construction/U1-backend-api/functional-design/business-logic-model.md`
