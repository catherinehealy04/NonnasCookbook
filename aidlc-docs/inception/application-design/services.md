# Services — NonnasCookbook

This document defines the four deployable services, their orchestration responsibilities, and how they coordinate work.

---

## Service Inventory

| Service | Container | Language | Hosts Components | Scaling Behaviour |
|---|---|---|---|---|
| `backend-api` | FastAPI (Python) | Python 3.12 | C-01 to C-10 | Stateless; horizontal scaling possible |
| `extraction-worker` | Python worker | Python 3.12 | C-11 to C-16 | Horizontal scaling = parallel extraction throughput |
| `meal-plan-worker` | Python worker | Python 3.12 | C-17 to C-20 | Horizontal scaling = parallel plan generation |
| `frontend` | Angular SPA + Nginx | TypeScript 5 | C-21 to C-29 | Static; CDN-cacheable in future |

Plus shared infrastructure: PostgreSQL (with pgvector extension), Redis, Ollama.

---

## Service 1: `backend-api`

**Role**: Single source of truth for all client requests. Owns the database. Coordinates async work via Redis.

**Orchestration Responsibilities**:
1. **Authenticate every request** (C-01 guards run before any controller).
2. **Authorize at object and action level** (verify caller owns/may access the target resource).
3. **Validate inputs** at the API boundary (Pydantic schemas).
4. **Coordinate database transactions** — all multi-step operations (e.g. recipe + categories + favourites) wrapped in a single transaction.
5. **Dispatch async work** — when a long-running operation is requested (scan upload, meal plan generation), publish a job to Redis and return a job/recipe ID immediately.
6. **Respond to status polls** — frontend polls for processing status; backend reads the row state from the database (workers update the DB directly).
7. **Apply security headers** on all responses (SECURITY-04).
8. **Emit audit logs** for every authentication, authorization, and admin action (C-10).

**Public Endpoints**: `/api/auth/*`, `/api/users/*`, `/api/invitations/*`, `/api/recipes/*`, `/api/search`, `/api/admin/review/*`, `/api/favourites/*`, `/api/meal-plans/*`, `/api/categories/*`, `/api/storage/*`.

**Internal Communication**:
- → PostgreSQL: SQLAlchemy + async driver (asyncpg)
- → Redis: enqueue jobs; never reads worker results from Redis directly (results are written to the database by the worker)
- → Storage backend: file save / read for scans
- → Ollama: not directly called by backend-api in MVP (only workers call Ollama)

---

## Service 2: `extraction-worker`

**Role**: Long-running background service that processes one extraction job at a time per worker.

**Orchestration Responsibilities**:
1. **Subscribe to the `extraction` Redis queue** at startup; one consumer per worker process.
2. **Acquire job lease** to prevent duplicate processing.
3. **Pipeline orchestration** for each job:
   - Read scan from Storage (C-09)
   - OCR (C-12) → returns text + per-region confidence
   - Extraction LLM (C-13) → returns structured ExtractedRecipe + per-field confidence
   - Classifier (C-14) → returns CategoryPredictions
   - Calibrator (C-15) → returns single overall confidence + auto-accept decision
4. **Persist results** to the database in a single transaction:
   - Update the Recipe row with extracted fields
   - Insert RecipeCategory join rows
   - Set `processing_status = approved` (auto-accept) or `pending_review`
   - Set `confidence_score`
5. **Trigger embedding** (C-16) for newly approved recipes.
6. **Handle failures** with retry with exponential backoff; after N attempts, mark as `extraction_failed` and surface in admin error log.
7. **Acknowledge or NACK the message** on the queue.
8. **Emit structured logs** with the job ID, recipe ID, and pipeline stage timings.

**Internal Communication**:
- ← Redis: consumes `extraction` queue
- → Storage backend: read scan
- → Ollama HTTP API: extraction LLM and embedding model
- → Local classifier (in-process): no external call; the trained model is loaded into memory at worker startup
- → PostgreSQL: write results

---

## Service 3: `meal-plan-worker`

**Role**: Background service that generates meal plans using RAG over the recipe collection.

**Orchestration Responsibilities**:
1. **Subscribe to the `meal_plan` Redis queue** at startup.
2. **Pipeline orchestration** for each job:
   - Embed the plan request (C-16, reused embedding service)
   - Retrieve top-K candidate recipes via pgvector similarity + hard filters (C-18)
   - Generate the plan via the fine-tuned LLM (C-19)
   - Validate that no hallucinated recipes appear (re-check IDs against candidate set)
   - Aggregate the shopping list (C-20)
3. **Persist results** to the database:
   - Insert MealPlan row with chosen recipe IDs, rationale text, status `complete`
   - Insert ShoppingList rows
4. **Handle failure modes**:
   - Insufficient candidates → return plan with status `insufficient_recipes` + diagnostic message
   - LLM hallucination after retries → mark `failed` with operator-readable reason
5. **Acknowledge the message**.

**Internal Communication**:
- ← Redis: consumes `meal_plan` queue
- → PostgreSQL (incl. pgvector): retrieve candidates + write plan
- → Ollama HTTP API: embedding model + plan-generation LLM

---

## Service 4: `frontend`

**Role**: Angular SPA served as static assets via Nginx; talks to the backend over REST.

**Orchestration Responsibilities** (within the SPA):
1. **Authentication state**: store JWT in memory + httpOnly cookie; auto-refresh; redirect to login on 401.
2. **Route protection** via `AuthGuard` and `AdminGuard`.
3. **API client**: single `ApiClient` service handles all HTTP, JWT injection, error normalization, retry on transient errors.
4. **Status polling**: for upload and meal-plan flows, poll the backend for status until completion or timeout.
5. **Optimistic UI**: favourite toggle and review-edits update the UI immediately; rollback on failure.
6. **Lazy loading**: the Admin Module (C-26) is lazy-loaded so Viewer-only sessions don't download admin code.

**Internal Communication**:
- → `backend-api` over HTTPS REST + JWT
- No direct access to PostgreSQL, Redis, or Ollama

---

## Service Orchestration: End-to-End Flows

### Flow A: Upload and Auto-Extract a Recipe

```
Catherine                  Frontend         backend-api       Storage      Redis    extraction-worker   PostgreSQL    Ollama
   |                          |                 |                |           |             |                 |            |
   |--upload scan------------>|                 |                |           |             |                 |            |
   |                          |--POST /upload-->|                |           |             |                 |            |
   |                          |                 |--save scan---->|           |             |                 |            |
   |                          |                 |<-storage ref---|           |             |                 |            |
   |                          |                 |--create Recipe (status=pending)-------------->|            |            |
   |                          |                 |--enqueue ExtractionJob------>|             |                 |            |
   |                          |<-recipe id, 202-|                |           |             |                 |            |
   |<-"processing..."---------|                 |                |           |             |                 |            |
   |                          |                                              |--consume--->|                 |            |
   |                          |                                              |             |--read scan----->|            |
   |                          |                                              |             |--OCR (Tesseract local)        |
   |                          |                                              |             |--LLM extract-------------------|
   |                          |                                              |             |--classifier (in-process)      |
   |                          |                                              |             |--calibrate---->|            |
   |                          |                                              |             |--write fields, status, confidence---|
   |                          |                                              |             |--embed (if approved)----------|
   |                          |--poll status--->|                 |          |             |                 |            |
   |                          |                 |--read recipe state---------|             |                 |            |
   |                          |<-status: approved/pending_review-|           |             |                 |            |
```

### Flow B: Generate a Meal Plan

```
Aoife          Frontend     backend-api    Redis    meal-plan-worker     PostgreSQL+pgvector    Ollama
  |               |              |            |             |                    |                 |
  |--request----->|              |            |             |                    |                 |
  |               |--POST /meal-plans-------->|             |                    |                 |
  |               |              |--insert MealPlan(status=pending)------------->|                 |
  |               |              |--enqueue MealPlanJob---->|             |                    |                 |
  |               |<--plan id, 202-|            |             |                    |                 |
  |<--"planning..."-|            |            |             |                    |                 |
  |               |                          |--consume--->|                    |                 |
  |               |                          |             |--embed request---------------------->|
  |               |                          |             |--vector search + filters------>|                 |
  |               |                          |             |<-candidates-------|                    |                 |
  |               |                          |             |--LLM plan generation--------------->|
  |               |                          |             |--validate no hallucination          |
  |               |                          |             |--aggregate shopping list            |
  |               |                          |             |--write MealPlan (status=complete)->|                 |
  |               |--poll status->|            |             |                    |                 |
  |               |              |--read plan-|             |                    |                 |
  |               |<-plan + shopping list--|              |             |                    |                 |
```

---

## Cross-Service Concerns

| Concern | Implementation |
|---|---|
| **Service discovery** | Docker Compose internal DNS (`backend-api`, `redis`, `postgres`, `ollama`) |
| **Configuration** | Environment variables loaded via Pydantic Settings (backend) and Angular environment files (frontend) |
| **Secrets** | `.env` file in MVP (gitignored); future: Docker secrets or cloud secrets manager |
| **Logging** | All services emit JSON-structured logs to stdout; Docker collects and aggregates |
| **Health checks** | `GET /health` on backend-api; worker health = "consumed and acked a job in the last N seconds" |
| **Tracing** | Request ID generated at backend-api boundary; propagated to workers via job payload; included in all logs |
| **Schema migrations** | Alembic for PostgreSQL; runs on backend-api startup or via separate migration container |
