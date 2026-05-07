# U1 Backend API — Code Generation Summary

## File Inventory (68 files)

### Project Configuration (3 files)
| File | Purpose |
|------|---------|
| `backend-api/pyproject.toml` | uv project config; shared-contracts editable path dep; dev group (testcontainers, hypothesis, pytest-benchmark) |
| `backend-api/alembic.ini` | Alembic CLI config; `sqlalchemy.url` overridden by env.py at runtime |
| `backend-api/alembic/env.py` | Async Alembic env; reads `DATABASE_URL_RAW` for migration runs |

### Database Migrations (2 files)
| File | Purpose |
|------|---------|
| `backend-api/alembic/__init__.py` | Package marker |
| `backend-api/alembic/versions/0001_initial.py` | Full schema: all tables, FTS trigger (`update_recipe_search_vector`), GIN index on `search_vector`, ivfflat embedding index, JSONB ingredient columns |

### Application Core (5 files)
| File | Purpose |
|------|---------|
| `backend-api/backend_api/__init__.py` | Package marker |
| `backend-api/backend_api/settings.py` | Pydantic-settings `Settings`; reads `JWT_SECRET_KEY`, `INTERNAL_TOKEN`, `DATABASE_URL`, `DATABASE_URL_RAW`, `CORS_ORIGINS_RAW`; wildcard CORS validator |
| `backend-api/backend_api/logging_config.py` | structlog pipeline with `SensitiveFieldFilter`; json/console renderers |
| `backend-api/backend_api/exceptions.py` | `AppError` hierarchy, `ErrorCode` enum, `ErrorResponse` schema |
| `backend-api/backend_api/main.py` | FastAPI factory; LIFO middleware (SecurityHeaders → RequestId → CORS → BodySize); tiered exception handlers; rate limiter; public + internal router inclusion |

### Database Layer (4 files)
| File | Purpose |
|------|---------|
| `backend-api/backend_api/db/__init__.py` | Package marker |
| `backend-api/backend_api/db/models.py` | SQLAlchemy 2.x async ORM models: `User`, `Recipe`, `Ingredient`, `JobResult`, `Favourite`, `MealPlan` |
| `backend-api/backend_api/db/session.py` | `AsyncEngine` + `async_sessionmaker`; `get_db()` FastAPI dependency |
| `backend-api/backend_api/db/query_builder.py` | `RecipeQueryBuilder` composable pattern; critical: `col.contains([{"value": v}])` list form for JSONB array containment |

### Domain Layer (3 files)
| File | Purpose |
|------|---------|
| `backend-api/backend_api/domain/__init__.py` | Package marker |
| `backend-api/backend_api/domain/status_machine.py` | `StatusMachine` with immutable `frozenset` of 8 transitions including `("PENDING","FAILED")` (BR-STATUS-08) |
| `backend-api/backend_api/domain/idempotency.py` | `IdempotencyGuard`; SELECT FOR UPDATE + INSERT in caller's open transaction; raises `IdempotencyConflictError` on duplicate |

### Middleware (4 files)
| File | Purpose |
|------|---------|
| `backend-api/backend_api/middleware/__init__.py` | Package marker |
| `backend-api/backend_api/middleware/security_headers.py` | Injects HSTS, X-Content-Type-Options, X-Frame-Options, CSP (NFR-U1-SEC-03) |
| `backend-api/backend_api/middleware/request_id.py` | Generates/forwards `X-Request-ID`; binds to structlog context |
| `backend-api/backend_api/middleware/body_size.py` | Rejects bodies > `MAX_PAYLOAD_BYTES`; returns `ErrorResponse`-shaped 413 (PBT-04 compliance) |

### Clients (3 files)
| File | Purpose |
|------|---------|
| `backend-api/backend_api/clients/__init__.py` | Package marker |
| `backend-api/backend_api/clients/redis_client.py` | `get_redis()` dependency; `enqueue_extraction_job()`, `enqueue_embedding_refresh()`, `enqueue_meal_plan_job()` |
| `backend-api/backend_api/storage/local_storage.py` | `LocalStorage`; stream-to-disk under `STORAGE_ROOT`; path traversal guard |

### Storage (2 files)
| File | Purpose |
|------|---------|
| `backend-api/backend_api/storage/__init__.py` | Package marker |
| `backend-api/backend_api/storage/local_storage.py` | Streaming file write; path traversal check; delete by recipe ID |

### Services (11 files)
| File | Purpose |
|------|---------|
| `backend-api/backend_api/services/__init__.py` | Package marker |
| `backend-api/backend_api/services/auth_service.py` | JWT issue/verify; bcrypt hash/verify; IP-keyed rate limit via slowapi |
| `backend-api/backend_api/services/user_service.py` | Register (duplicate email → 409), get profile |
| `backend-api/backend_api/services/upload_service.py` | Commit-then-enqueue (DP-U1-UPLOAD-01); PENDING→FAILED on Redis failure (BR-STATUS-08) |
| `backend-api/backend_api/services/recipe_service.py` | CRUD; soft delete; `get_scan_file()` enforces APPROVED + not-deleted (DP-U1-SCAN-01) |
| `backend-api/backend_api/services/search_service.py` | FTS via `search_vector @@ plainto_tsquery`; embedding similarity via pgvector `<=>` |
| `backend-api/backend_api/services/review_service.py` | `approve_recipe()` with pre-approval gate; non-blocking `EmbeddingRefreshJob` enqueue; `embedding_enqueue_failed` audit on failure; `warnings` field in response |
| `backend-api/backend_api/services/favourite_service.py` | Toggle favourite; list with LEFT JOIN is-favourited flag |
| `backend-api/backend_api/services/meal_plan_service.py` | Create meal plan; poll status; list by user |
| `backend-api/backend_api/services/health_service.py` | `check_ready()`: fresh `asyncpg.connect()` (not pool) for DB probe + Redis ping |
| `backend-api/backend_api/services/embedding_service.py` | `update_embedding()` for direct embedding updates from internal endpoint |

### Routers — Public (6 files)
| File | Purpose |
|------|---------|
| `backend-api/backend_api/routers/__init__.py` | Package marker |
| `backend-api/backend_api/routers/auth.py` | `POST /auth/login`, `POST /auth/logout`, `POST /auth/register` |
| `backend-api/backend_api/routers/users.py` | `GET /users/me`, `PATCH /users/me` |
| `backend-api/backend_api/routers/recipes.py` | 11 recipe endpoints (upload, list, search, detail, update, delete, approve, reject, scan, poll, start) |
| `backend-api/backend_api/routers/favourites.py` | `POST /favourites/{id}`, `DELETE /favourites/{id}`, `GET /favourites` |
| `backend-api/backend_api/routers/meal_plans.py` | `POST /meal-plans`, `GET /meal-plans/{id}`, `GET /meal-plans` |
| `backend-api/backend_api/routers/health.py` | `GET /health/live`, `GET /health/ready` |

### Routers — Internal (3 files)
| File | Purpose |
|------|---------|
| `backend-api/backend_api/routers/internal/__init__.py` | Package marker |
| `backend-api/backend_api/routers/internal/recipes.py` | `/internal/recipes/{id}/start` (BR-STATUS-07), `/internal/recipes/{id}/extraction-result` (IdempotencyGuard), `/internal/recipes/{id}/extraction-failed`, `/internal/recipes/{id}/embedding` |
| `backend-api/backend_api/routers/internal/meal_plans.py` | `/internal/meal-plans/{id}/result`, `/internal/meal-plans/{id}/failed` |

### Tests — Unit (7 files)
| File | Purpose |
|------|---------|
| `backend-api/backend_api/tests/__init__.py` | Package marker |
| `backend-api/backend_api/tests/conftest.py` | Fast-CI conftest; FastAPI test client with mocked DB + Redis via `dependency_override` |
| `backend-api/backend_api/tests/unit/__init__.py` | Package marker |
| `backend-api/backend_api/tests/unit/test_status_machine.py` | PBT-U1-01 — all valid transitions; all invalid pairs; includes PENDING→FAILED (BR-STATUS-08) |
| `backend-api/backend_api/tests/unit/test_idempotency.py` | Mock happy-path; `IdempotencyConflictError` on pre-existing row; concurrency tested in integration |
| `backend-api/backend_api/tests/unit/test_start_states.py` | PBT-U1-08 — all 6 recipe states → correct /start response per BR-STATUS-07 |
| `backend-api/backend_api/tests/unit/test_error_handlers.py` | PBT-04 (all non-2xx → valid ErrorResponse), PBT-05 (ErrorCode→HTTP status map) |
| `backend-api/backend_api/tests/unit/test_middleware.py` | NFR-U1-SEC-02 (CORS rejects unlisted origin), NFR-U1-SEC-03 (all 4 security headers) |
| `backend-api/backend_api/tests/unit/test_rate_limiter.py` | NFR-U1-SEC-04 — 5 requests allowed; 6th → 429 + Retry-After; no reset on success |

### Tests — Integration (9 files)
| File | Purpose |
|------|---------|
| `backend-api/backend_api/tests/integration/__init__.py` | Package marker |
| `backend-api/backend_api/tests/integration/conftest.py` | testcontainers Postgres 17 (pgvector) + Redis 7; session-scoped; runs Alembic migrations |
| `backend-api/backend_api/tests/integration/test_health.py` | NFR-U1-REL-02 — ready 503 when Postgres stopped; 503 when Redis stopped; live always 200 |
| `backend-api/backend_api/tests/integration/test_idempotency.py` | PBT-U1-05 — same ExtractionResult twice → one row; concurrent delivery → SELECT FOR UPDATE serialises |
| `backend-api/backend_api/tests/integration/test_browse.py` | PBT-U1-03 (soft-deleted excluded), PBT-U1-04 (is_favourited LEFT JOIN) |
| `backend-api/backend_api/tests/integration/test_review.py` | PBT-U1-06 (partial update semantics), PBT-U1-07 (pre-approval gate) |
| `backend-api/backend_api/tests/integration/test_fts.py` | PBT-U1-09 — FTS on JSONB ingredient shapes (null quantity/unit, empty raw) |
| `backend-api/backend_api/tests/integration/test_perf/__init__.py` | Package marker |
| `backend-api/backend_api/tests/integration/test_perf/conftest.py` | 500-recipe seed fixture (session-scoped) |
| `backend-api/backend_api/tests/integration/test_perf/test_endpoint_latency.py` | NFR-U1-PERF-01 — pytest-benchmark; mean+2σ ≤ latency budget for browse/search/detail/poll |

### Build & CI (6 files)
| File | Purpose |
|------|---------|
| `backend-api/Dockerfile` | Multi-stage build; WORKDIR `/workspace` mirrors monorepo; `--no-editable` for self-contained venv |
| `backend-api/Dockerfile.dockerignore` | BuildKit auto-loads by Dockerfile path; excludes .venv, __pycache__, .pytest_cache |
| `ci/fast.yml` | Every push: uv sync → uv audit → unit tests |
| `ci/integration.yml` | PRs/main: uv sync → integration tests + benchmarks (testcontainers, no pre-provisioned services) |
| `infra/docker-compose.dev.yml` | Dev overlay: backend-api hot-reload + source volume mount (read-only) |
| `infra/.env.example` | Environment template including U1 vars |

---

## Design Pattern Implementation

| Pattern | ID | Implementation File |
|---------|----|--------------------|
| Commit-then-enqueue | DP-U1-UPLOAD-01 | `services/upload_service.py` |
| Scan access control | DP-U1-SCAN-01 | `services/recipe_service.py` → `get_scan_file()` |
| Composable query builder | DP-U1-QUERY-01 | `db/query_builder.py` → `RecipeQueryBuilder` |
| Idempotency guard | DP-U1-IDEM-01 | `domain/idempotency.py` → `IdempotencyGuard` |
| Non-blocking embedding enqueue | DP-U1-EMBED-01 | `services/review_service.py` → `approve_recipe()` |
| Status machine transitions | DP-U1-STATUS-01 | `domain/status_machine.py` → `StatusMachine` |
| LIFO middleware ordering | DP-U1-MW-01 | `main.py` → `add_middleware()` calls |
| Worker write prohibition | BR-ARCH-01 | `routers/internal/` — workers use callbacks only |

---

## Story-to-Endpoint Mapping

| User Story | Endpoint | Method | Router File |
|-----------|---------|--------|-------------|
| US-01: Upload scan | `/recipes/upload` | POST | `routers/recipes.py` |
| US-02: Poll status | `/recipes/{id}/status` | GET | `routers/recipes.py` |
| US-03: Browse recipes | `/recipes` | GET | `routers/recipes.py` |
| US-04: Search recipes | `/recipes/search` | GET | `routers/recipes.py` |
| US-05: View recipe | `/recipes/{id}` | GET | `routers/recipes.py` |
| US-06: View scan | `/recipes/{id}/scan` | GET | `routers/recipes.py` |
| US-07: Review recipe | `/recipes/{id}` | PATCH | `routers/recipes.py` |
| US-08: Approve recipe | `/recipes/{id}/approve` | POST | `routers/recipes.py` |
| US-09: Reject recipe | `/recipes/{id}/reject` | POST | `routers/recipes.py` |
| US-10: Delete recipe | `/recipes/{id}` | DELETE | `routers/recipes.py` |
| US-11: Start extraction | `/recipes/{id}/start` | POST | `routers/recipes.py` |
| US-12: Toggle favourite | `/favourites/{id}` | POST/DELETE | `routers/favourites.py` |
| US-13: List favourites | `/favourites` | GET | `routers/favourites.py` |
| US-14: Create meal plan | `/meal-plans` | POST | `routers/meal_plans.py` |
| US-15: Poll meal plan | `/meal-plans/{id}` | GET | `routers/meal_plans.py` |
| US-16: Register | `/auth/register` | POST | `routers/auth.py` |
| US-17: Login | `/auth/login` | POST | `routers/auth.py` |
| US-18: Health probes | `/health/live`, `/health/ready` | GET | `routers/health.py` |
| INT-01: Worker start | `/internal/recipes/{id}/start` | POST | `routers/internal/recipes.py` |
| INT-02: Extraction result | `/internal/recipes/{id}/extraction-result` | POST | `routers/internal/recipes.py` |
| INT-03: Extraction failed | `/internal/recipes/{id}/extraction-failed` | POST | `routers/internal/recipes.py` |
| INT-04: Update embedding | `/internal/recipes/{id}/embedding` | POST | `routers/internal/recipes.py` |
| INT-05: Meal plan result | `/internal/meal-plans/{id}/result` | POST | `routers/internal/meal_plans.py` |
| INT-06: Meal plan failed | `/internal/meal-plans/{id}/failed` | POST | `routers/internal/meal_plans.py` |

---

## PBT Coverage Table

| PBT ID | Description | Test File | CI Pipeline |
|--------|------------|-----------|-------------|
| PBT-U1-01 | All valid status transitions succeed; all invalid pairs raise | `tests/unit/test_status_machine.py` | Fast |
| PBT-U1-02 | Status machine includes PENDING→FAILED (BR-STATUS-08) | `tests/unit/test_status_machine.py` | Fast |
| PBT-U1-03 | Soft-deleted recipes excluded from browse/search | `tests/integration/test_browse.py` | Integration |
| PBT-U1-04 | is_favourited LEFT JOIN correctness | `tests/integration/test_browse.py` | Integration |
| PBT-U1-05 | Idempotent delivery — same ExtractionResult → one row | `tests/integration/test_idempotency.py` | Integration |
| PBT-U1-06 | Partial update semantics (PATCH preserves unset fields) | `tests/integration/test_review.py` | Integration |
| PBT-U1-07 | Pre-approval gate rejects missing title/ingredients/instructions | `tests/integration/test_review.py` | Integration |
| PBT-U1-08 | /start response table — all 6 recipe states per BR-STATUS-07 | `tests/unit/test_start_states.py` | Fast |
| PBT-U1-09 | FTS on varied JSONB ingredient shapes (null qty/unit, empty raw) | `tests/integration/test_fts.py` | Integration |
| PBT-04 | All non-2xx responses validate as ErrorResponse | `tests/unit/test_error_handlers.py` | Fast |
| PBT-05 | ErrorCode → HTTP status map is exhaustive | `tests/unit/test_error_handlers.py` | Fast |
| NFR-U1-PERF-01 | Browse/search/detail/poll mean+2σ ≤ latency budget | `tests/integration/test_perf/test_endpoint_latency.py` | Integration |
| NFR-U1-REL-02 | /health/ready 503 when Postgres or Redis unavailable | `tests/integration/test_health.py` | Integration |
| NFR-U1-SEC-02 | CORS rejects unlisted origins | `tests/unit/test_middleware.py` | Fast |
| NFR-U1-SEC-03 | All 4 security headers present on every response | `tests/unit/test_middleware.py` | Fast |
| NFR-U1-SEC-04 | Rate limiter: 6th login request from same IP → 429 + Retry-After | `tests/unit/test_rate_limiter.py` | Fast |

---

## Known Constraints

| Constraint | Value | Rationale |
|-----------|-------|-----------|
| `EMBEDDING_DIM` | 768 | Matches `nomic-embed-text` output dimension; ivfflat index built at this size; changing requires migration + re-index |
| No `asyncio.create_task()` | N/A | Background tasks must use `BackgroundTasks` or Redis queue; bare `create_task()` escapes request lifetime and can silently drop on shutdown |
| CORS wildcard blocked | N/A | `must_not_be_wildcard` validator in `Settings`; SECURITY-08 requirement |
| `--no-editable` in Docker | N/A | Makes venv self-contained; editable `.pth` link would reference `/workspace/shared-contracts/` which doesn't exist in final stage |
| Build context = repo root | N/A | Required for `COPY shared-contracts/` in Dockerfile; must run as `docker build -f backend-api/Dockerfile .` |
| BR-ARCH-01 | N/A | U2/U3 workers never write directly to DB; all state transitions via /internal/* endpoints |
| PBT test split | N/A | PBT-U1-01/02/08 and PBT-04/05 in fast CI (in-memory); PBT-U1-03..07/09 and NFR-U1-PERF-01 in integration CI (real DB) |
