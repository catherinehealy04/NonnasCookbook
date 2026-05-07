# U1 Backend API — Code Generation Plan

**Unit**: U1 Backend API
**Code location**: `backend-api/` (workspace root — NEVER `aidlc-docs/`)
**Documentation location**: `aidlc-docs/construction/U1-backend-api/code/`
**Project type**: Greenfield multi-unit monorepo

**Stories implemented**: US-01 (upload), US-02 (registration/invite), US-03 (extraction dispatch), US-04 (browse), US-05 (review), US-06 (detail), US-07 (audit trail), US-08 (search), US-09 (favourites), US-10 (meal plan request), US-11 (meal plan result), US-12 (meal plan browse), US-13 (meal plan detail)

**Dependencies satisfied**: U0 shared-contracts (complete), U5 infrastructure (complete)

**Design sources**:
- `aidlc-docs/construction/U1-backend-api/functional-design/`
- `aidlc-docs/construction/U1-backend-api/nfr-requirements/`
- `aidlc-docs/construction/U1-backend-api/nfr-design/`
- `aidlc-docs/construction/U1-backend-api/infrastructure-design/`

**Key design patterns to implement** (from `nfr-design-patterns.md`):
- DP-U1-MID-01: Middleware stack (LIFO add_middleware order)
- DP-U1-ERR-01: Tiered exception handlers (always ErrorResponse)
- DP-U1-DB-01: Request-scoped AsyncSession dependency
- DP-U1-UPLOAD-01: Commit-then-enqueue with PENDING→FAILED on enqueue failure
- DP-U1-IDEM-01: IdempotencyGuard (SELECT FOR UPDATE + INSERT in one transaction)
- DP-U1-STATUS-01: Immutable ALLOWED_TRANSITIONS frozenset + atomic WHERE clause
- DP-U1-RL-01: slowapi IP-keyed rate limiter on login
- DP-U1-HEALTH-01: /health/live + /health/ready (fresh asyncpg connection for DB probe)
- DP-U1-LOG-01: structlog with contextvars, sensitive field masking
- DP-U1-QUERY-01: RecipeQueryBuilder (base→filters→fts→pagination)
- DP-U1-FTS-01: search_vector trigger in Alembic migration
- DP-U1-SCAN-01: Scan streaming with IDOR + processing_status check

**State machine amendment**: `RECIPE_ALLOWED_TRANSITIONS` must include `("PENDING", "FAILED")` (BR-STATUS-08 — upload enqueue failure).

---

## Phase A — Project Configuration (Steps 1–2)

- [x] **Step 1** — `backend-api/pyproject.toml`
  - All production deps (fastapi, uvicorn, sqlalchemy, asyncpg, pgvector, alembic, pydantic-settings, passlib[argon2], PyJWT, slowapi, limits, structlog, redis[asyncio], httpx, aiofiles)
  - Dev dependency group (pytest, pytest-asyncio, pytest-benchmark, hypothesis, testcontainers[postgres,redis], anyio[trio], coverage[toml])
  - `[tool.uv.sources]` shared-contracts local path source (`editable = true` for local dev)
  - `[tool.pytest.ini_options]` asyncio_mode = "auto"
  - `[tool.coverage.run]` source = ["backend_api"]

- [x] **Step 2** — `backend-api/alembic.ini` + `backend-api/alembic/env.py`
  - `alembic.ini`: minimal config pointing to `backend_api/db/models.py` metadata; reads `DATABASE_URL` from env
  - `alembic/env.py`: async Alembic setup using `asyncpg`; imports `Base` from `backend_api.db.models`

---

## Phase B — Application Core (Steps 3–6)

- [x] **Step 3** — `backend-api/backend_api/settings.py`
  - `pydantic_settings.BaseSettings` class reading from env
  - Fields: `database_url`, `database_url_raw`, `redis_url`, `jwt_secret_key`, `internal_token`, `cors_origins` (parsed from comma-separated string), `log_format`, `log_level`, `storage_root` (Path), `max_upload_bytes`, `max_upload_files`
  - Cached `get_settings()` FastAPI dependency

- [x] **Step 4** — `backend-api/backend_api/logging_config.py`
  - `configure_logging(log_format, log_level)` function
  - Processor chain: merge_contextvars, add_log_level, add_logger_name, TimeStamper, SensitiveFieldFilter, StackInfoRenderer, JSONRenderer or ConsoleRenderer
  - `SensitiveFieldFilter`: strips `password`, `password_hash`, `token`, `access_token`, `authorization`, `x-internal-token`, `jwt`
  - Called from `main.py` lifespan

- [x] **Step 5** — `backend-api/backend_api/exceptions.py`
  - `IdempotencyConflictError(original_created_at: datetime)`
  - `InvalidTransitionError(message: str)`
  - `ConcurrentModificationError(entity_id: UUID)`
  - `EnqueueError(message: str)`
  - `StorageError(message: str)`

- [x] **Step 6** — `backend-api/backend_api/main.py`
  - FastAPI app factory with lifespan context manager (configure logging, init Redis client)
  - Middleware registration in LIFO order: BodySize → CORS → RequestId → SecurityHeaders
  - Exception handler registration: RequestValidationError, HTTPException, Exception (all produce ErrorResponse)
  - Router inclusion: all public routers + internal router (prefix `/internal`)
  - Rate limiter state: `app.state.limiter = Limiter(key_func=get_remote_address)`

---

## Phase C — Database Layer (Steps 7–10)

- [x] **Step 7** — `backend-api/backend_api/db/models.py`
  - All 9 ORM models from `domain-entities.md` Section 2:
    `UserOrm`, `InvitationOrm`, `RecipeOrm` (with `search_vector`), `RecipeScanOrm` (with `mime_type`), `RecipeEmbeddingOrm`, `FavouriteOrm`, `MealPlanOrm`, `JobResultOrm` (with `callback_type`), `AuditLogOrm`
  - UNIQUE constraints, indexes, FK relationships

- [x] **Step 8** — `backend-api/backend_api/db/session.py`
  - `create_async_engine` with pool settings from `nfr-requirements.md` NFR-U1-REL-01
  - `async_sessionmaker` with `expire_on_commit=False`
  - `get_session()` async generator dependency

- [x] **Step 9** — `backend-api/backend_api/db/query_builder.py`
  - `RecipeQueryBuilder` with `base()`, `apply_filters()`, `apply_fts()`, `apply_pagination()`, `build()`
  - `base()`: LEFT JOIN favourites, WHERE APPROVED + not deleted
  - `apply_filters()`: JSONB `contains([{"value": v}])` per dimension (list form, not dict)
  - `apply_fts()`: `search_vector @@ plainto_tsquery`, order by `ts_rank_cd`
  - Non-FTS browse default: `ORDER BY recipes.created_at DESC`

- [x] **Step 10** — `backend-api/alembic/versions/0001_initial.py`
  - All 9 table CREATE statements (matching DDL from `domain-entities.md` Section 1 exactly)
  - `update_recipe_search_vector` PL/pgSQL trigger function
  - `trig_recipe_search_vector` trigger (BEFORE INSERT OR UPDATE)
  - All indexes: status, approved_public (partial), awaiting_review (partial), cuisine/dietary/course/season GIN, search_vector GIN, embeddings ivfflat, favourites, job_results, audit_log

---

## Phase D — Domain Layer (Steps 11–12)

- [x] **Step 11** — `backend-api/backend_api/domain/status_machine.py`
  - `RECIPE_ALLOWED_TRANSITIONS: frozenset` — 8 pairs including `("PENDING", "FAILED")` (BR-STATUS-08)
  - `MEAL_PLAN_ALLOWED_TRANSITIONS: frozenset` — 3 pairs
  - `transition_recipe(from_status, to_status)` — raises `InvalidTransitionError`
  - `transition_meal_plan(from_status, to_status)`

- [x] **Step 12** — `backend-api/backend_api/domain/idempotency.py`
  - `IdempotencyGuard` class with `check_and_reserve(idempotency_key, target_id, callback_type, response_hash)`
  - SELECT FOR UPDATE + INSERT in caller's open transaction
  - Raises `IdempotencyConflictError` on duplicate key

---

## Phase E — Middleware (Step 13)

- [x] **Step 13** — All 3 middleware files
  - `backend-api/backend_api/middleware/security_headers.py`: `SecurityHeadersMiddleware` (nosniff, X-Frame-Options: DENY, Referrer-Policy, Cache-Control: no-store)
  - `backend-api/backend_api/middleware/request_id.py`: `RequestIdMiddleware` (reads/generates X-Request-ID, binds to structlog contextvars, echoes on response)
  - `backend-api/backend_api/middleware/body_size.py`: `BodySizeMiddleware` (passes multipart, enforces MAX_PAYLOAD_BYTES on others, returns `ErrorResponse`-shaped 413 body)

---

## Phase F — Infrastructure Clients (Step 14)

- [x] **Step 14** — Infrastructure clients
  - `backend-api/backend_api/clients/redis_client.py`: async Redis client, `get_redis()` dependency, `lpush()` wrapper for job enqueuing
  - `backend-api/backend_api/storage/local_storage.py`: `LocalStorage` class, `write_scans(files)` → list of relative paths, `resolve_path(storage_path)` → absolute path

---

## Phase G — Services (Steps 15–18)

- [x] **Step 15** — Auth + User services
  - `auth_service.py`: `create_access_token()`, `verify_password()`, `get_current_user()` dependency (JWT decode, 401 on failure), `require_admin()` dependency
  - `user_service.py`: `register_user()` (validate token, Argon2id hash, INSERT user, mark invitation used), `create_invitation()`, `get_user_profile()`

- [x] **Step 16** — Recipe + Search services
  - `recipe_service.py`: `get_recipe_detail()`, `soft_delete_recipe()`, `restore_recipe()`, `get_scan_file()` (IDOR check + processing_status check per DP-U1-SCAN-01)
  - `search_service.py`: `browse_recipes()`, `search_recipes()` — both via `RecipeQueryBuilder`; paginated; `is_favourited` + `is_nonna_recipe` included

- [x] **Step 17** — Upload + Review services
  - `upload_service.py`: `upload_recipe()` — validate files, write to storage, INSERT recipe row (commit), enqueue ExtractionJob; on enqueue failure → PENDING→FAILED + audit + raise `EnqueueError` (DP-U1-UPLOAD-01)
  - `review_service.py`: `approve_recipe()` (BR-APPROVE-01 pre-check, promote to APPROVED, enqueue EmbeddingRefreshJob); if EmbeddingRefreshJob enqueue fails: log WARN + INSERT `audit_log` with `action='embedding_enqueue_failed'`; recipe stays APPROVED; approval response includes `warnings: list[str]` with the failure message if enqueue failed (non-blocking per BR-APPROVE-03). `reject_recipe()`, `reprocess_recipe()` (FAILED/REJECTED→PENDING + increment reprocessing_count), `patch_recipe()` (partial update)

- [x] **Step 18** — Remaining services
  - `embedding_service.py`: `store_embedding_result()` (IdempotencyGuard, INSERT recipe_embeddings, callback_type='embedding_result')
  - `meal_plan_service.py`: `create_meal_plan()`, `get_meal_plan()`, `list_meal_plans()`, `store_meal_plan_result()` (IdempotencyGuard, store MealPlanPayload JSONB, construct MealPlan on read per BR-MEAL-03)
  - `favourite_service.py`: `add_favourite()` (BR-FAV-01 check), `remove_favourite()`, `list_favourites()`
  - `health_service.py`: `check_liveness()`, `check_readiness()` (fresh asyncpg connect + Redis PING per DP-U1-HEALTH-01)

---

## Phase H — Routers (Steps 19–22)

- [x] **Step 19** — Auth + Users + Health routers
  - `routers/auth.py`: `POST /api/auth/login` (rate-limited, JWT response), `POST /api/auth/logout` (204)
  - `routers/users.py`: `POST /api/register`, `GET /api/users/me`, `POST /api/invitations` (ADMIN)
  - `routers/health.py`: `GET /health/live`, `GET /health/ready` (no auth)

- [x] **Step 20** — Recipes router
  - `routers/recipes.py`: all 11 recipe endpoints — GET /api/recipes (browse), GET /api/recipes/{id}, POST /api/recipes/upload (ADMIN, multipart), PATCH /api/recipes/{id} (ADMIN), POST /api/recipes/{id}/approve (ADMIN), POST /api/recipes/{id}/reject (ADMIN), POST /api/recipes/{id}/reprocess (ADMIN), DELETE /api/recipes/{id} (ADMIN), POST /api/recipes/{id}/restore (ADMIN), GET /api/search, GET /api/recipes/{id}/scans/{scan_id}

- [x] **Step 21** — Favourites + Meal Plans routers
  - `routers/favourites.py`: GET /api/favourites, POST /api/favourites, DELETE /api/favourites/{recipe_id}
  - `routers/meal_plans.py`: POST /api/meal-plans, GET /api/meal-plans, GET /api/meal-plans/{id}

- [x] **Step 22** — Internal routers
  - `routers/internal/recipes.py`: POST /internal/recipes/{id}/start (BR-STATUS-07 state table), POST /internal/recipes/{id}/extraction-result (IdempotencyGuard), POST /internal/recipes/{id}/embedding, POST /internal/recipes/{id}/failure
  - `routers/internal/meal_plans.py`: POST /internal/meal-plans/{id}/start, POST /internal/meal-plans/{id}/result, POST /internal/meal-plans/{id}/failure

---

## Phase I — Unit Tests (Steps 23–24)

- [x] **Step 23** — Unit test infrastructure + core unit tests
  - `tests/conftest.py` (fast CI): FastAPI test client with mocked DB and Redis dependencies via `dependency_override`
  - `tests/unit/test_status_machine.py`: PBT-U1-01 — all valid transitions succeed; all invalid pairs raise; includes `("PENDING","FAILED")` (BR-STATUS-08)
  - `tests/unit/test_idempotency.py`: happy-path mock only — single delivery with mocked session calls `check_and_reserve` and inserts one row; `IdempotencyConflictError` is raised when the mock returns a pre-existing row. **Real transaction/concurrency behavior (SELECT FOR UPDATE, concurrent duplicate delivery) is tested in integration Step 25 against a real DB.**
  - `tests/unit/test_start_states.py`: PBT-U1-08 — response table for all 6 recipe states (PENDING→200, IN_PROGRESS→200, AWAITING_REVIEW/APPROVED/REJECTED/FAILED→422); uses mocked session returning each status

- [x] **Step 24** — Security + middleware unit tests
  - `tests/unit/test_error_handlers.py`: PBT-04 (every non-2xx validates as ErrorResponse), PBT-05 (ErrorCode→HTTP status map)
  - `tests/unit/test_middleware.py`: NFR-U1-SEC-02 (CORS rejects unlisted origin), NFR-U1-SEC-03 (all 4 security headers present)
  - `tests/unit/test_rate_limiter.py`: NFR-U1-SEC-04 — slowapi counts ALL login requests from the same IP (not just failures); test: 5 requests from the same IP succeed (200/401 depending on credentials); 6th request from same IP within window returns 429 with `Retry-After` header; after window expiry (mocked), requests are allowed again. No "reset on success" — the rate limiter is IP/all-requests, not failure-counting.

---

## Phase J — Integration Tests (Steps 25–26)

- [x] **Step 25** — Integration test infrastructure + health + idempotency
  - `tests/integration/conftest.py`: `testcontainers` Postgres 17 (pgvector/pgvector:pg17) + Redis 7; session-scoped; Alembic migrations run against test DB including FTS trigger and all indexes
  - `tests/integration/test_health.py`: NFR-U1-REL-02 — ready endpoint probes both deps; 503 when Postgres stopped; 503 when Redis stopped; live always 200
  - `tests/integration/test_idempotency.py`: PBT-U1-05 (real DB) — same `ExtractionResult` delivered twice in the same test; assert exactly one row in `job_results`; assert second delivery returns 409 IDEMPOTENCY_CONFLICT with `details.created_at`; concurrent delivery via two async tasks should still produce exactly one row (SELECT FOR UPDATE serialises them)

- [x] **Step 26** — Integration PBTs + performance benchmarks
  - `tests/integration/test_browse.py`: PBT-U1-03 (soft-deleted recipes excluded from browse/search), PBT-U1-04 (is_favourited LEFT JOIN correctness)
  - `tests/integration/test_review.py`: PBT-U1-06 (partial update semantics), PBT-U1-07 (pre-approval gate rejects missing title/ingredients/instructions)
  - `tests/integration/test_fts.py`: PBT-U1-09 — insert recipe with realistic Ingredient JSONB; assert `search_vector @@ plainto_tsquery('english', ingredient_name)` for varied shapes (null quantity, null unit, empty raw)
  - `tests/integration/test_perf/conftest.py`: 500-recipe seed fixture (session-scoped)
  - `tests/integration/test_perf/test_endpoint_latency.py`: NFR-U1-PERF-01 — pytest-benchmark, mean+2σ ≤ budget for browse/search/detail/poll

---

## Phase K — Build & CI Artefacts (Steps 27–29)

- [x] **Step 27** — Dockerfile + .dockerignore
  - `backend-api/Dockerfile`: implement the **canonical revised version** from `infrastructure-design.md` Section 1 — the one with WORKDIR `/workspace/`, `COPY shared-contracts/ ./shared-contracts/`, `COPY backend-api/pyproject.toml backend-api/uv.lock ./backend-api/`, `WORKDIR /workspace/backend-api`, `uv sync --frozen --no-dev --compile-bytecode --no-editable`, and final-stage `COPY` paths prefixed with `backend-api/`. Do NOT use the earlier (inconsistent) single-context version.
  - `backend-api/Dockerfile.dockerignore`: repo-root-relative patterns from Section 2 (not `backend-api/.dockerignore`; BuildKit loads it by Dockerfile path)

- [x] **Step 28** — CI + dev compose
  - `ci/fast.yml`: uv sync → uv audit → unit tests on every push
  - `ci/integration.yml`: uv sync → integration tests + benchmarks on PRs/main
  - `infra/docker-compose.dev.yml`: backend-api dev overlay (--reload, source volume mount)

- [x] **Step 29** — Makefile + env additions
  - `infra/Makefile`: add `build-backend-api`, `dev`, `dev-down`, `shell-backend`, `logs-backend` targets
  - `infra/.env.example`: append U1 vars (DATABASE_URL, DATABASE_URL_RAW, JWT_SECRET_KEY, INTERNAL_TOKEN, CORS_ORIGINS, LOG_FORMAT, LOG_LEVEL, STORAGE_ROOT, MAX_UPLOAD_BYTES, MAX_UPLOAD_FILES)

---

## Phase L — Documentation (Step 30)

- [x] **Step 30** — Code summary
  - `aidlc-docs/construction/U1-backend-api/code/code-summary.md`: file inventory (all 50+ files), design pattern implementation table (DP-U1-* → implementation file), story-to-endpoint mapping, PBT coverage table, known constraints (EMBEDDING_DIM=768, no asyncio.create_task rule)

---

## Summary

| Phase | Steps | Scope |
|---|---|---|
| A — Project Config | 1–2 | pyproject.toml, alembic.ini, env.py |
| B — Application Core | 3–6 | settings, logging, exceptions, main |
| C — Database Layer | 7–10 | ORM models, session, query builder, migration |
| D — Domain Layer | 11–12 | status machine, idempotency guard |
| E — Middleware | 13 | 3 middleware classes |
| F — Clients | 14 | Redis client, local storage |
| G — Services | 15–18 | 11 services across 4 steps |
| H — Routers | 19–22 | 7 router modules, 11 recipe + 3 auth/user + 3 favourite + 3 meal-plan + 2 health + 7 internal endpoints |
| I — Unit Tests | 23–24 | conftest + 6 unit test files |
| J — Integration Tests | 25–26 | conftest + 6 integration test files + perf |
| K — Build & CI | 27–29 | Dockerfile, CI YAML, dev compose, Makefile |
| L — Documentation | 30 | code-summary.md |
| **Total** | **30 steps** | |

**Story coverage**: All 13 stories (US-01..US-13) are implemented across Phases G–H.
