# U1 Backend API — Business Logic Model

This document shows **how data flows** through U1's components.

**Architectural invariant**: U2 and U3 never write to the database directly. Every state change in this document that originates from a worker does so via a U1 `/internal/*` endpoint. Workers may read from Postgres (U3 reads recipes + embeddings for RAG). See BR-ARCH-01. It is the runtime complement to `domain-entities.md` (what shapes exist) and `business-rules.md` (what constraints apply). All CP-Public, CP-Callback, and CP-Job boundary models are from `shared_contracts`; IP-Internal shapes are defined in `domain-entities.md`.

---

## 1. Upload & Ingestion Flow

Triggered by admin uploading one or more scan images for a new recipe.

```
Admin UI
    |
    | POST /api/recipes/upload  (multipart: scans[] + is_nonna_recipe form field)
    | JWT: role=ADMIN required (BR-AUTH-05)
    v
C-05 Upload & Ingestion
    |
    | 1. Validate file count (>= 1) and MIME types (image/jpeg, image/png, image/webp, application/pdf)
    | 2. Write scan files to storage volume; record paths in recipe_scans[]
    | 3. INSERT recipes row:
    |      processing_status = 'PENDING'
    |      is_nonna_recipe = <form field>
    |      created_by_user_id = current_user.user_id
    |      reprocessing_count = 0
    | 4. INSERT recipe_scans row(s) with storage paths + sort_order
    | 5. Enqueue ExtractionJob (CP-Job):
    |      job_id = new UUID
    |      recipe_id = new recipe_id
    |      scan_paths = [storage paths]
    |      attempt = 1
    | 6. Log to audit_log: action='uploaded'
    v
Response: 202 Accepted { recipe_id, status: "PENDING" }
```

**Boundary discipline**: scans are persisted before enqueuing — if Redis is unavailable, the recipe row exists in PENDING and can be manually re-enqueued. No orphaned storage objects.

---

## 2. Extraction Callback Flow

Triggered by U2 posting the extraction result (or failure) to the internal endpoint.

```
U2 Extraction Worker
    |
    | Step A — signal job start (PENDING → IN_PROGRESS):
    | POST /internal/recipes/{id}/start
    | X-Internal-Token: <INTERNAL_TOKEN>
    | Body: JobStartNotification { job_id, correlation_id, started_at }
    v
C-05 Upload & Ingestion — /start handler
    | 1. Validate X-Internal-Token
    | 2. StatusMachine.transition('PENDING' → 'IN_PROGRESS')
    | 3. UPDATE recipes SET processing_status='IN_PROGRESS'
    | (no idempotency guard — /start is best-effort; duplicate /start calls are accepted
    |  if already IN_PROGRESS, the transition is a no-op)
    v
Response: 200 {}

U2 Extraction Worker (extraction pipeline runs)
    |
    | Step B — post result (IN_PROGRESS → AWAITING_REVIEW):
    | POST /internal/recipes/{id}/extraction-result
    | X-Internal-Token: <INTERNAL_TOKEN>
    | Body: ExtractionResult (CP-Callback, versioned, strict)
    v
C-06 Review Workflow — internal handler
    |
    | 1. Validate X-Internal-Token (BR-AUTH-04)
    | 2. Check schema_version (returns 409 SCHEMA_VERSION_MISMATCH if mismatch)
    | 3. IdempotencyGuard:
    |    SELECT job_results WHERE idempotency_key = :key FOR UPDATE
    |    --> if found: return 409 IDEMPOTENCY_CONFLICT (BR-IDEM-01, BR-MIRROR-04)
    | 4. StatusMachine.transition('IN_PROGRESS' → 'AWAITING_REVIEW')
    |    (returns 422 if not IN_PROGRESS — worker must call /start first)
    | 5. UPDATE recipes SET:
    |       processing_status = 'AWAITING_REVIEW'
    |       review_status = 'UNREVIEWED'
    |       title, description, ingredients, instructions, cuisine, course,
    |       dietary, season, servings, cook_time_minutes, prep_time_minutes
    |         (all from ExtractionResult.extracted, may be null)
    |       overall_confidence = ExtractionResult.confidence.overall_confidence
    |       confidence_report = ExtractionResult.confidence (JSONB)
    |       classifier_version = ExtractionResult.classifier_version
    |       extraction_llm_version = ExtractionResult.extraction_llm_version
    |       updated_at = NOW()
    | 6. INSERT job_results (idempotency_key, target_id=recipe_id, ...)
    | 7. Log to audit_log: action='extraction_complete'
    | All steps 4-7 in ONE transaction (commit or rollback together)
    v
Response: 201 Created {}

--- Failure path ---

U2 Extraction Worker (retry budget exhausted)
    |
    | POST /internal/recipes/{id}/failure
    | Body: JobFailure (CP-Callback)
    v
    | 1..3 same as above (validate, schema_version, idempotency)
    | 4. StatusMachine.transition('IN_PROGRESS' → 'FAILED')
    | 5. UPDATE recipes SET processing_status='FAILED'
    | 6. INSERT job_results
    | 7. Log to audit_log: action='extraction_failed', changes={error_code, attempts}
    v
Response: 201 Created {}
```

---

## 3. Review Workflow (Approve / Reject / Re-process)

Triggered by admin in the review UI. The review queue shows all `AWAITING_REVIEW, deleted_at IS NULL` recipes.

```
Admin UI → GET /api/recipes  (filtered: processing_status=AWAITING_REVIEW in admin view)
         ← PaginatedResponse[RecipeDetail] with PartialExtractedRecipe content + confidence

Admin opens a recipe:
    |
    | PATCH /api/recipes/{id}/review-status  { review_status: "IN_REVIEW" }
    v UPDATE recipes SET review_status='IN_REVIEW' (BR-STATUS-04)

Admin edits fields:
    |
    | PATCH /api/recipes/{id}  { title: "...", ingredients: [...] }
    v
C-06 Review Workflow
    | 1. Load recipe (must be AWAITING_REVIEW; 404 otherwise for wrong status)
    | 2. Apply only non-None fields from RecipePatchRequest (partial update)
    | 3. UPDATE recipes SET review_status='EDITED', <changed fields>, updated_at=NOW()
    | 4. Log to audit_log: action='field_edited', changes={field: {before, after}}

--- APPROVE path ---

Admin clicks Approve:
    |
    | POST /api/recipes/{id}/approve
    v
C-06 Review Workflow
    | 1. Load recipe (must be AWAITING_REVIEW)
    | 2. BR-APPROVE-01: check title, ingredients, instructions are non-null/non-empty
    |    --> fail: 409 VALIDATION_ERROR with details listing failing fields
    | 3. Instantiate U0 Recipe (BR-MIRROR-07: only here)
    | 4. StatusMachine.transition('AWAITING_REVIEW' → 'APPROVED')
    | 5. UPDATE recipes SET
    |       processing_status='APPROVED'
    |       review_status='APPROVED'
    |       approved_by_user_id=current_user.user_id
    |       approved_at=NOW()
    | 6. Log to audit_log: action='approved'
    | 7. Enqueue EmbeddingRefreshJob to Redis queue 'embedding' (BR-APPROVE-03)
    |    (non-blocking; failure logged as warning, recipe stays APPROVED)
    v
Response: RecipeActionResponse { recipe_id, processing_status: APPROVED, reprocessing_count }

--- REJECT path ---

Admin clicks Reject:
    |
    | POST /api/recipes/{id}/reject
    v
    | 1. Load recipe (must be AWAITING_REVIEW)
    | 2. StatusMachine.transition('AWAITING_REVIEW' → 'REJECTED')
    | 3. UPDATE recipes SET processing_status='REJECTED', review_status='REJECTED'
    | 4. Log to audit_log: action='rejected'
    v
Response: RecipeActionResponse { recipe_id, processing_status: REJECTED, reprocessing_count }

--- REPROCESS path ---

Admin clicks Re-process (from REJECTED or FAILED):
    |
    | POST /api/recipes/{id}/reprocess
    v
    | 1. Load recipe (must be REJECTED or FAILED)
    | 2. StatusMachine.transition(current → 'PENDING')
    | 3. Atomic UPDATE: processing_status='PENDING', reprocessing_count+=1, review_status=NULL
    | 4. Enqueue new ExtractionJob (new job_id, same recipe_id, attempt=1) (BR-STATUS-05)
    | 5. Log to audit_log: action='reprocessed'
    v
Response: RecipeActionResponse { recipe_id, processing_status: PENDING, reprocessing_count: N }
```

---

## 4. Browse Flow (GET /api/recipes)

```
Authenticated User (ADMIN or VIEWER)
    |
    | GET /api/recipes?cuisine=italian&dietary=vegetarian&nonna_only=false&page=1&page_size=20
    v
C-03 Recipe + C-04 Search
    |
    | RecipeQueryBuilder:
    |   .base(current_user_id)
    |     --> FROM recipes
    |         LEFT JOIN favourites ON favourites.recipe_id = recipes.recipe_id
    |                             AND favourites.user_id = :current_user_id
    |         WHERE processing_status = 'APPROVED'
    |           AND deleted_at IS NULL
    |
    |   .apply_filters(params)
    |     --> AND cuisine @> ANY(ARRAY['{"value":"italian"}'])    -- if cuisine filter present
    |     --> AND dietary @> ANY(ARRAY['{"value":"vegetarian"}']) -- if dietary filter present
    |
    |   .apply_pagination(page=1, page_size=20)
    |     --> LIMIT 20 OFFSET 0
    |     --> COUNT(*) OVER() AS total_count
    |
    |   .build() → SQLAlchemy Select
    |
    | Execute query (AsyncSession)
    | Construct PaginatedResponse[RecipeSummary]:
    |   - is_favourited from LEFT JOIN result
    |   - is_nonna_recipe from recipes.is_nonna_recipe
    |   - all other fields from U0 RecipeSummary definition
    v
Response: 200 PaginatedResponse[RecipeSummary] wrapped in PublicResponse envelope (BR-MIRROR-05)
```

---

## 5. Search Flow (GET /api/search)

```
Authenticated User
    |
    | GET /api/search?q=pasta+with+tomato&cuisine=italian&page=1&page_size=20
    v
C-04 Search
    |
    | RecipeQueryBuilder:
    |   .base(current_user_id)           -- same base as browse
    |   .apply_filters(params)           -- same filters
    |   .apply_fts("pasta with tomato")
    |     --> AND recipes.search_vector @@ plainto_tsquery('english', :q)
    |     --> ORDER BY ts_rank_cd(recipes.search_vector, plainto_tsquery('english', :q)) DESC
    |     (search_vector covers: title A, description B, ingredients C, instructions D)
    |   .apply_pagination(page=1, page_size=20)
    |
    | Execute query (AsyncSession)
    | Construct PaginatedResponse[RecipeSummary]
    v
Response: 200 PaginatedResponse[RecipeSummary]
```

**Note**: Both browse and search responses include `is_favourited` and `is_nonna_recipe` on every `RecipeSummary` item (BR-BROWSE-06, domain-entities.md Section 4.1).

---

## 6. Meal Plan Flow (Request → Poll → Result)

```
Authenticated User (any role)
    |
    | POST /api/meal-plans
    | Body: PlanRequest (CP-Public, camelCase from Angular)
    v
C-08 Meal Plan
    | 1. Validate PlanRequest (U0 Pydantic validation: label registry checks, range checks)
    | 2. INSERT meal_plans: processing_status='PENDING', all request fields stored
    | 3. Enqueue MealPlanJob (CP-Job) to Redis queue 'meal_plan':
    |      job_id = new UUID
    |      plan_id = new plan_id
    |      request = PlanRequest (echoed)
    |      attempt = 1
    v
Response: 202 Accepted { plan_id, status: "PENDING", created_at }

---

Client polls (every 5s recommended):
    |
    | GET /api/meal-plans/{id}
    v
C-08 Meal Plan
    | 1. Fetch meal_plans row WHERE plan_id=:id AND user_id=:current_user_id (BR-MEAL-02)
    | 2. If processing_status IN ('PENDING', 'IN_PROGRESS'):
    |      return { plan_id, status, created_at }  (no plan data yet — BR-MEAL-04)
    | 3. If processing_status = 'APPROVED':
    |      Construct MealPlan (CP-Public) from plan_data + metadata
    |      return full MealPlan
    | 4. If processing_status = 'FAILED':
    |      return { plan_id, status: 'FAILED', created_at }
    v
Response: 200 (status shape or full MealPlan)

---

U3 signals start (mirrors recipe /start pattern):
    |
    | POST /internal/meal-plans/{id}/start
    | Body: JobStartNotification { job_id, correlation_id, started_at }
    v
    | StatusMachine.transition('PENDING' → 'IN_PROGRESS')
    | UPDATE meal_plans SET processing_status='IN_PROGRESS'
    v
Response: 200 {}

U3 posts result:
    |
    | POST /internal/meal-plans/{id}/result
    | Body: MealPlanResult (CP-Callback) containing MealPlanPayload (IP-Internal)
    v
C-08 Meal Plan — internal handler
    | 1. Validate X-Internal-Token (BR-AUTH-04)
    | 2. IdempotencyGuard check (BR-IDEM-01)
    | 3. StatusMachine.transition('IN_PROGRESS' → 'APPROVED')
    | 4. UPDATE meal_plans SET:
    |       processing_status='APPROVED'
    |       plan_data = result.plan (MealPlanPayload JSONB — NOT the public MealPlan)
    |       plan_llm_version = result.plan_llm_version
    |       rag_retriever_version = result.rag_retriever_version
    |       candidate_recipe_ids = result.candidate_recipe_ids
    | 5. INSERT job_results
    | 6. Log to audit_log: action='meal_plan_complete'
    v
Response: 201 Created {}
```

**Why plan_data is IP-Internal**: BR-MEAL-03. The CP-Public `MealPlan` (with camelCase aliasing) is assembled on read, not stored. This avoids serialisation drift if the U0 public schema evolves.

---

## 7. Favourites Flow

```
Add a favourite:
    |
    | POST /api/favourites  { recipe_id: "..." }
    v
C-07 Favourites
    | 1. Look up recipe: must be APPROVED and deleted_at IS NULL (BR-FAV-01)
    |    --> fail: 422 VALIDATION_ERROR
    | 2. INSERT INTO favourites (user_id, recipe_id, created_at)
    |       ON CONFLICT (user_id, recipe_id) DO NOTHING  (BR-FAV-02)
    v
Response: 201 Created

Remove a favourite:
    |
    | DELETE /api/favourites/{recipe_id}
    v
    | DELETE FROM favourites WHERE user_id=:uid AND recipe_id=:rid  (BR-FAV-03)
    v
Response: 204 No Content

List favourites:
    |
    | GET /api/favourites?page=1&page_size=20
    v
C-07 Favourites
    | 1. JOIN-based query: recipes INNER JOIN favourites ON ...
    |    WHERE favourites.user_id = :current_user_id
    |      AND recipes.processing_status = 'APPROVED'
    |      AND recipes.deleted_at IS NULL
    | 2. is_favourited is always TRUE in this response (it's a favourites list)
    | 3. Paginate (BR-PAGE-01)
    v
Response: 200 PaginatedResponse[RecipeSummary]
```

---

## 8. Invitation & Registration Flow

```
Admin creates an invitation:
    |
    | POST /api/invitations  { expires_in_days: 7 }
    | JWT: role=ADMIN required
    v
C-02 User Management
    | 1. Generate token = secrets.token_hex(32) (BR-INV-01)
    | 2. INSERT invitations: token, created_by_user_id, expires_at = NOW() + 7d
    | 3. Log to audit_log: action='invited'
    v
Response: 201 InvitationResponse { invitation_id, token, invite_url_path, expires_at }
Admin copies token and sends invite_url_path manually (e.g., iMessage) (Q5:A)

---

User registers:
    |
    | POST /api/register?token={64-char hex}
    | Body: RegisterRequest { username, password }
    v
C-02 User Management
    | 1. Look up invitation by token
    | 2. Check not expired (BR-INV-02): NOW() <= expires_at
    | 3. Check not used (BR-INV-03): used_by_user_id IS NULL
    | 4. Validate username (BR-INV-05) and password (BR-INV-06)
    | 5. Hash password with Argon2id (BR-AUTH-02)
    | 6. INSERT users: role='VIEWER' (BR-INV-04)
    | 7. UPDATE invitations SET used_by_user_id = new_user.user_id
    | 8. Log to audit_log: action='registered'
    v
Response: 201 { user_id, username, role }
```

---

## 9. Embedding Refresh Flow (Post-Approval)

```
C-06 Review Workflow (post-approval, non-blocking)
    |
    | Enqueue EmbeddingRefreshJob to Redis queue 'embedding':
    |   job_id = new UUID
    |   recipe_id = just-approved recipe_id
    |   approved_content = concatenated text of title + description + ingredients
    |   attempt = 1
    v

U2 Extraction Worker (Embedding sub-pipeline, same worker different path)
    |
    | Consume EmbeddingRefreshJob from 'embedding' queue
    | Generate vector embedding (768-dim) from approved_content using configured model
    | POST /internal/recipes/{id}/embedding
    | Body: EmbeddingResult (CP-Callback)
    v

C-03 Recipe — embedding handler
    | 1. Validate X-Internal-Token
    | 2. IdempotencyGuard check (BR-EMB-04)
    | 3. INSERT recipe_embeddings:
    |       recipe_id, embedding (VECTOR(768)), model_version, created_at=NOW()
    | 4. INSERT job_results
    | 5. Log to audit_log: action='embedding_stored', changes={model_version}
    v
Response: 201 Created {}
```

---

## 10. Component-to-Entity Map

Each component's read/write relationship with U1's entities and U0 contracts.

| Component | Tables (R/W) | U0 Models | U1 DTOs |
|---|---|---|---|
| C-01 Auth | `users` (R) | `ErrorResponse (W)`, `UserRole (R)` | `LoginRequest (R)`, `TokenResponse (W)` |
| C-02 User Management | `users` (W), `invitations` (W), `audit_log` (W) | `UserRole (W)` | `RegisterRequest (R)`, `InvitationResponse (W)`, `UserProfile (W)` |
| C-03 Recipe | `recipes` (R/W), `recipe_scans` (R), `recipe_embeddings` (W), `audit_log` (W) | `RecipeDetail (W)`, `RecipeActionResponse (W)` | `RecipeActionResponse (W)` |
| C-04 Search | `recipes` (R), `favourites` (R) | `RecipeSummary (W)` | `RecipeBrowseParams (R)`, `RecipeSearchParams (R)`, `RecipeQueryBuilder` |
| C-05 Upload & Ingestion | `recipes` (W), `recipe_scans` (W), `audit_log` (W) | `ExtractionJob (W)` | `RecipeUploadMetadata (R)` |
| C-06 Review Workflow | `recipes` (W), `job_results` (W), `audit_log` (W) | `ExtractionResult (R)`, `JobFailure (R)`, `Recipe (W — sole writer)`, `ErrorResponse (W)` | `RecipePatchRequest (R)`, `RecipeActionResponse (W)`, `EmbeddingRefreshJob (W)` |
| C-07 Favourites | `favourites` (W), `recipes` (R) | `RecipeSummary (W)` | `FavouriteAddRequest (R)` |
| C-08 Meal Plan | `meal_plans` (W), `job_results` (W), `audit_log` (W) | `MealPlanJob (W)`, `MealPlanResult (R)`, `MealPlan (W)`, `PlanRequest (R)` | `PaginatedResponse[MealPlan] (W)` |
| C-09 Storage | `recipe_scans` (R) | (none — manages file I/O only) | (none) |
| C-10 Audit & Logging | `audit_log` (W) | all cross-process models (correlation_id extraction) | (none) |

---

## 11. Full Status State Diagram

### Recipe `processing_status` (Q2:C)

```
                    [admin uploads]
                          |
                       PENDING  <───────────────────────────────────────────────────┐
                          |                                                         |
                    [worker calls /internal/{id}/start]                            |
                          |                                                         |
                     IN_PROGRESS                                                    |
                    /           \                                                   |
        [ExtractionResult]   [JobFailure]                                           |
                /                   \                                               |
        AWAITING_REVIEW            FAILED ──[admin reprocess]── reprocessing_count++
                |
        [review_status machine runs in parallel]
                |
        [admin approves / rejects]
               / \
        APPROVED   REJECTED ──[admin reprocess]── reprocessing_count++
                                                         |
                                                      PENDING (same recipe_id, new job_id)
```

### `review_status` (advisory, within AWAITING_REVIEW only)

```
NULL (not AWAITING_REVIEW)
    |
    [→ AWAITING_REVIEW]
    |
UNREVIEWED → IN_REVIEW → EDITED → APPROVED  (→ processing_status = APPROVED)
                      ↘         ↗ REJECTED  (→ processing_status = REJECTED)
                    (admin decides)

On re-process (REJECTED/FAILED → PENDING): review_status reset to NULL.
```

### Soft-delete (orthogonal to `processing_status`)

```
deleted_at NULL  ──[admin DELETE]──>  deleted_at = NOW()
                                            |
                                    [admin POST /restore]
                                            |
                                      deleted_at = NULL
```

`deleted_at` is independent of `processing_status`. A REJECTED recipe may be soft-deleted. An APPROVED recipe may be soft-deleted (removes it from public browse).

---

## 12. Key Architectural Decisions Summary

| Decision | Choice | Why |
|---|---|---|
| Q1: JWT strategy | Access-only, 8-hour JWT | Minimal surface area; small private family app |
| Q2: Status machine | Strict linear + `reprocessing_count` | Retry visibility without stateful complexity |
| Q3: Browse/search | Separate `/api/recipes` + `/api/search`, shared `RecipeQueryBuilder` | C-04 Search is a first-class component; clean architecture boundary |
| Q4: Pagination | Offset-based (page + page_size, max 100) | Right-sized for hundreds of recipes |
| Q5: Invitation flow | Token in API response; admin shares manually | Zero email infra at MVP |
| Q6: is_favourited | LEFT JOIN in every list/detail query | No N+1; UI needs it on every card |
| Q7: Embedding storage | Separate `recipe_embeddings` table | Multiple model versions; re-embedding without touching recipes table |
| Q8: Delete | Soft-delete (`deleted_at`); REJECTED/FAILED stay in DB via status | History preservation; enables restore; avoids FK cascade surprises |
| Q9: Meal plan API | Three endpoints (POST + GET/{id} + GET list), client polls | Simplest async pattern for 5–30s generation |
| Q10: Idempotency | Check-and-insert in one transaction; return 409 | Matches U0 BR-ERR-04 exactly |
