# U1 Backend API — Logical Components

This document maps the NFR design patterns from `nfr-design-patterns.md` to the physical package layout, service boundaries, and infrastructure components that implement them.

---

## 1. Package Layout

```
backend-api/
├── pyproject.toml              # pinned deps; lock file: requirements.lock
├── Dockerfile
├── alembic/
│   ├── alembic.ini
│   ├── env.py
│   └── versions/
│       └── 0001_initial.py    # schema + FTS trigger (DP-U1-FTS-01)
└── backend_api/
    ├── main.py                 # FastAPI app factory, middleware registration (DP-U1-MID-01)
    ├── settings.py             # pydantic-settings; reads env vars
    ├── logging_config.py       # structlog setup (DP-U1-LOG-01)
    ├── db/
    │   ├── session.py          # engine, AsyncSessionLocal, get_session dep (DP-U1-DB-01)
    │   ├── models.py           # SQLAlchemy ORM (all tables from domain-entities.md)
    │   └── query_builder.py    # RecipeQueryBuilder (DP-U1-QUERY-01)
    ├── domain/
    │   ├── status_machine.py   # ALLOWED_TRANSITIONS frozensets (DP-U1-STATUS-01)
    │   └── idempotency.py      # IdempotencyGuard (DP-U1-IDEM-01)
    ├── middleware/
    │   ├── security_headers.py # SecurityHeadersMiddleware
    │   ├── request_id.py       # RequestIdMiddleware (binds structlog context)
    │   └── body_size.py        # BodySizeMiddleware
    ├── routers/
    │   ├── auth.py             # C-01 Auth — login, logout; rate limiter decorator (DP-U1-RL-01)
    │   ├── users.py            # C-02 User Management — register, me, invitations
    │   ├── recipes.py          # C-03 Recipe + C-04 Search + C-05 Upload + C-06 Review Workflow
    │   ├── favourites.py       # C-07 Favourites
    │   ├── meal_plans.py       # C-08 Meal Plan
    │   ├── health.py           # /health/live + /health/ready (DP-U1-HEALTH-01)
    │   └── internal/
    │       ├── recipes.py      # /internal/recipes/{id}/start, extraction-result, embedding, failure
    │       └── meal_plans.py   # /internal/meal-plans/{id}/start, result, failure
    ├── services/
    │   ├── auth_service.py          # JWT issuance, password verify
    │   ├── user_service.py          # registration, invitation management
    │   ├── recipe_service.py        # browse, detail, soft delete, restore
    │   ├── upload_service.py        # file write + commit-then-enqueue (DP-U1-UPLOAD-01)
    │   ├── review_service.py        # approve, reject, reprocess; BR-APPROVE-01
    │   ├── search_service.py        # FTS query via RecipeQueryBuilder
    │   ├── favourite_service.py     # add, remove, list
    │   ├── meal_plan_service.py     # create plan, poll, result callback
    │   ├── embedding_service.py     # store embedding result, enqueue refresh
    │   └── health_service.py        # DB + Redis probes (DP-U1-HEALTH-01)
    ├── storage/
    │   └── local_storage.py    # C-09 Storage — write_scans(), delete_scan(), scan path resolution
    ├── clients/
    │   └── redis_client.py     # async Redis connection; lpush for job queues
    ├── exceptions.py           # IdempotencyConflictError, InvalidTransitionError, ConcurrentModificationError
    └── tests/
        ├── conftest.py         # app fixture, mock deps (fast CI)
        ├── unit/
        │   ├── test_status_machine.py    # PBT-U1-01 (pure logic)
        │   ├── test_idempotency.py       # PBT-U1-05 (mocked session)
        │   ├── test_error_handlers.py    # PBT-04, PBT-05, PBT-06
        │   ├── test_middleware.py        # NFR-U1-SEC-02..03
        │   ├── test_rate_limiter.py      # NFR-U1-SEC-04
        │   └── test_start_states.py     # PBT-U1-08
        └── integration/
            ├── conftest.py              # testcontainers Postgres + Redis (DP-U1-DB-01)
            ├── test_browse.py           # PBT-U1-03 (soft-delete), PBT-U1-04 (is_favourited)
            ├── test_review.py           # PBT-U1-06 (patch), PBT-U1-07 (approve gate)
            ├── test_fts.py              # PBT-U1-09 (trigger coverage)
            ├── test_health.py           # NFR-U1-REL-02
            └── test_perf/
                ├── conftest.py          # 500-recipe seed fixture
                └── test_endpoint_latency.py  # NFR-U1-PERF-01 (pytest-benchmark)
```

---

## 2. Infrastructure Components

| Component | Technology | Config source | Role |
|---|---|---|---|
| Web server | Uvicorn (ASGI, single worker) | `CMD` in Dockerfile | Runs FastAPI app |
| Database | PostgreSQL 17 + pgvector | `DATABASE_URL` env var | Persistence; FTS via `search_vector` GIN index |
| Cache / job queue | Redis 7 | `REDIS_URL` env var | Extraction, meal-plan, and embedding job queues |
| Migrations | Alembic (dedicated Compose service) | `DATABASE_URL` env var | Schema migrations, FTS trigger creation |
| File storage | Local Docker volume | `STORAGE_ROOT` env var | Scan images (JPEG, PNG, WebP, PDF) |
| Rate limiter | slowapi (in-process, in-memory) | — | Login brute-force protection |
| Structured logging | structlog | `LOG_FORMAT`, `LOG_LEVEL` env vars | JSON logs in prod; console in dev |

---

## 3. Middleware Stack (Request Flow)

```
HTTP request
    │
    ▼
SecurityHeadersMiddleware   [adds X-Content-Type-Options, X-Frame-Options, Referrer-Policy, Cache-Control]
    │
    ▼
RequestIdMiddleware         [reads/generates X-Request-ID; binds to structlog contextvars]
    │
    ▼
CORSMiddleware              [validates Origin against CORS_ORIGINS; sets Access-Control headers]
    │
    ▼
BodySizeMiddleware          [rejects non-multipart bodies > MAX_PAYLOAD_BYTES; passes multipart through]
    │
    ▼
FastAPI routing
    │
    ├── JWT dependency (Depends)      [validates Bearer token on /api/* except login + register]
    ├── InternalToken dependency      [validates X-Internal-Token on /internal/*]
    └── slowapi rate limiter (decorator) [5/15min per IP on POST /api/auth/login]
    │
    ▼
Route handler
    │
    ▼
Exception handlers          [RequestValidationError → 422, HTTPException → status, Exception → 500]
                             [all produce ErrorResponse; no stack traces in body (NFR-U1-SEC-06)]
    │
    ▼
SecurityHeadersMiddleware   [sets headers on the outgoing response]
```

---

## 4. Service Layer — Component Mapping

| Application design component | Service / router | Patterns applied |
|---|---|---|
| C-01 Auth | `auth_service.py`, `routers/auth.py` | DP-U1-RL-01 (rate limit), DP-U1-ERR-01 (error handler) |
| C-02 User Management | `user_service.py`, `routers/users.py` | DP-U1-DB-01 (session) |
| C-03 Recipe | `recipe_service.py`, `routers/recipes.py` | DP-U1-QUERY-01 (browse), DP-U1-SCAN-01 (streaming) |
| C-04 Search | `search_service.py`, `routers/recipes.py` | DP-U1-QUERY-01 (FTS), DP-U1-FTS-01 (search_vector) |
| C-05 Upload & Ingestion | `upload_service.py`, `routers/recipes.py` | DP-U1-UPLOAD-01 (commit-then-enqueue) |
| C-06 Review Workflow | `review_service.py`, `routers/recipes.py`, `routers/internal/recipes.py` | DP-U1-STATUS-01, DP-U1-IDEM-01 |
| C-07 Favourites | `favourite_service.py`, `routers/favourites.py` | DP-U1-DB-01 |
| C-08 Meal Plan | `meal_plan_service.py`, `routers/meal_plans.py`, `routers/internal/meal_plans.py` | DP-U1-STATUS-01, DP-U1-IDEM-01 |
| C-09 Storage | `storage/local_storage.py` | — |
| C-10 Audit & Logging | `AuditLogOrm` writes in every service; structlog via DP-U1-LOG-01 | DP-U1-LOG-01 |

---

## 5. CI Configuration

### Fast CI job (`ci/fast.yml` — runs on every push)

```yaml
steps:
  - run: pytest backend-api/backend_api/tests/unit/ -v
      --hypothesis-seed=0
      -p no:randomly       # deterministic order
```

Tests: unit PBTs (PBT-04..06, PBT-U1-01, PBT-U1-02, PBT-U1-08), middleware tests, rate limiter tests.
No database container required.

### Integration CI job (`ci/integration.yml` — runs on PRs and pushes to main)

```yaml
steps:
  - run: pytest backend-api/backend_api/tests/integration/ -v
      --hypothesis-seed=0
      -p no:randomly
      --benchmark-warmup=on
      --benchmark-min-rounds=5
```

Tests: DB-touching PBTs (PBT-U1-03..07, PBT-U1-09), health check probes, endpoint latency benchmarks. Uses `testcontainers-python` — no pre-provisioned DB required in CI.

---

## 6. Environment Variables

| Variable | Default (`.env.example`) | Description |
|---|---|---|
| `DATABASE_URL` | `postgresql+asyncpg://...?ssl=prefer` | SQLAlchemy asyncpg DSN |
| `DATABASE_URL_RAW` | `postgresql://...` | Raw asyncpg DSN for health probe direct connection |
| `REDIS_URL` | `redis://:${REDIS_PASSWORD}@redis:6379/0` | Redis connection URL |
| `JWT_SECRET_KEY` | `CHANGE_ME` | HS256 signing key |
| `INTERNAL_TOKEN` | `CHANGE_ME` | X-Internal-Token for /internal/* |
| `CORS_ORIGINS` | `http://localhost:4200` | Comma-separated allowed origins |
| `LOG_FORMAT` | `console` (dev) / `json` (prod) | structlog renderer |
| `LOG_LEVEL` | `INFO` | Python log level |
| `STORAGE_ROOT` | `/data/scans` | Base path for scan file storage |
| `MAX_UPLOAD_BYTES` | `52428800` (50 MB) | Multipart upload size cap |
| `MAX_UPLOAD_FILES` | `10` | Max files per upload request |

`DATABASE_URL_RAW` is needed because `asyncpg.connect()` in the health check (DP-U1-HEALTH-01) takes a `postgresql://` DSN, not the `postgresql+asyncpg://` SQLAlchemy variant.

---

## 7. Cross-Unit Obligation X-U1-01 — U5 Healthcheck Amendment

The U5 `infra/docker-compose.yml` backend-api service healthcheck must be updated. The change to apply:

```yaml
# infra/docker-compose.yml — backend-api service
healthcheck:
  test: ["CMD", "curl", "-f", "http://localhost:8000/health/ready"]
  interval: 10s
  timeout: 5s
  retries: 5
  start_period: 30s
```

This replaces the previously generated `/health` path with `/health/ready`. The `service_healthy` condition on dependent services (extraction-worker, meal-plan-worker) uses this probe and will now correctly wait for both DB and Redis to be reachable before the workers start.
