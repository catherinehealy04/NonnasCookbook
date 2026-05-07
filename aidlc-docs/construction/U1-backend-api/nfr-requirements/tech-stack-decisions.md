# U1 Backend API — Tech Stack Decisions

This document records every technology choice made during the U1 NFR Requirements stage. Decisions made in earlier stages (Application Design, Functional Design) are noted but not restated in full.

Each entry has an ID (`TS-U1-<n>`), a decision, a rationale, and an NFR it satisfies.

---

## Already-decided stack (from Application Design + Functional Design)

| Component | Decision | Decided at |
|---|---|---|
| Web framework | FastAPI (async) | Application Design |
| ORM | SQLAlchemy 2.x (async, asyncpg driver) | Application Design |
| Database | PostgreSQL 17 + pgvector extension | Application Design + U5 |
| Cache / queue | Redis 7 | Application Design + U5 |
| Password hashing | `passlib[argon2]` (Argon2id) | Functional Design BR-AUTH-02 |
| JWT | `python-jose[cryptography]` or `PyJWT`, HS256 | Functional Design BR-AUTH-01 |
| Migrations | Alembic (run via dedicated Compose service) | U5 Infrastructure Design |
| Pydantic | v2 (shared with U0 contracts) | U0 |

---

## New decisions from this stage

### TS-U1-01 — Rate limiting: `slowapi`

**Decision**: Use `slowapi` (a `limits`-backed rate-limit middleware for FastAPI) for in-process rate limiting on `POST /api/auth/login`.

**Config**:
- Backend: in-memory (`InMemoryRateLimiter`)
- Limit: `5/15minutes` keyed on request body `email` field (extracted in the login handler before rate-check)
- Response on limit exceeded: `429 Too Many Requests` with `Retry-After: 900` header

**Rationale**: Q5:B — adds brute-force protection for the login endpoint without requiring Redis infrastructure changes. In-process state resets on container restart; acceptable for MVP (restarting U1 clears the window, which is unlikely to matter for a small private app). Redis-backed option (Q5:C) deferred to post-MVP if needed.

**NFR**: NFR-U1-SEC-04.

**Dependencies**: `slowapi`, `limits`.

---

### TS-U1-02 — Structured logging: `structlog`

**Decision**: Use `structlog` with two renderer modes controlled by `LOG_FORMAT` env var:
- `json` (default, production): `structlog.processors.JSONRenderer()`
- `console` (dev): `structlog.dev.ConsoleRenderer(colors=True)`

**Processor chain** (applied in order):
1. `structlog.stdlib.add_log_level`
2. `structlog.stdlib.add_logger_name`
3. `structlog.processors.TimeStamper(fmt="iso", utc=True)`
4. `SensitiveFieldFilter(fields={"password", "password_hash", "token", "access_token", "authorization", "x-internal-token"})` — custom processor that replaces matching key values with `"[REDACTED]"`
5. `structlog.processors.StackInfoRenderer()`
6. Renderer (JSON or Console)

`LOG_LEVEL` env var (default: `INFO`) controls the stdlib logger that structlog wraps.

**`request_id` and `correlation_id` injection**:
- `RequestIdMiddleware` (FastAPI middleware) reads or generates `X-Request-ID` and binds it to the structlog context at request start via `structlog.contextvars.bind_contextvars(request_id=...)`
- Internal callback handlers bind `correlation_id` from the job payload the same way

**Rationale**: Q6:A — `structlog` provides processor composability (easy to add/remove field stripping) and a clean dev/prod mode split. `python-json-logger` (Q6:B) lacks the processor pipeline for automatic field masking.

**NFR**: NFR-U1-OBS-01, SECURITY-03.

**Dependencies**: `structlog`.

---

### TS-U1-03 — CORS: `FastAPI CORSMiddleware` with env-var allowlist

**Decision**: Mount `starlette.middleware.cors.CORSMiddleware` with:

```python
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,   # list[str] from CORS_ORIGINS env var
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
)
```

`settings.cors_origins` parses `CORS_ORIGINS` (comma-separated, e.g., `http://localhost:4200`). Empty string → no origins allowed (production safe default if env var is unset).

**Rationale**: Q3:A — env-var-driven allowlist satisfies SECURITY-08 (no wildcard on authenticated endpoints) and survives domain changes without a code release.

**NFR**: NFR-U1-SEC-02, SECURITY-08.

**Dependencies**: None (starlette is already a FastAPI dependency).

---

### TS-U1-04 — Security headers: custom middleware

**Decision**: A lightweight custom `SecurityHeadersMiddleware` (Starlette `BaseHTTPMiddleware`) sets four headers on every response:

```python
response.headers["X-Content-Type-Options"] = "nosniff"
response.headers["X-Frame-Options"] = "DENY"
response.headers["Referrer-Policy"] = "strict-origin-when-cross-origin"
response.headers["Cache-Control"] = "no-store"
```

No third-party dependency (starlette `BaseHTTPMiddleware` is built-in). Applied before `CORSMiddleware` in the middleware stack.

**Rationale**: Q4:A — the four headers are the applicable security header set for a JSON API. `Content-Security-Policy` is for HTML; `Strict-Transport-Security` belongs at the TLS terminator.

**NFR**: NFR-U1-SEC-03, SECURITY-04.

**Dependencies**: None.

---

### TS-U1-05 — Database pool: SQLAlchemy `create_async_engine` settings

**Decision**:

```python
engine = create_async_engine(
    settings.database_url,           # asyncpg DSN; ssl=prefer at MVP
    pool_size=5,
    max_overflow=10,
    pool_timeout=30,
    pool_pre_ping=True,
    pool_recycle=3600,
)
```

`settings.database_url` reads from `DATABASE_URL` env var. `.env.example` documents:
```
# MVP (local Compose): ssl=prefer
DATABASE_URL=postgresql+asyncpg://user:pass@postgres:5432/nonnas_cookbook?ssl=prefer

# Production (any non-local): ssl=require + ca cert
# DATABASE_URL=postgresql+asyncpg://user:pass@host:5432/nonnas_cookbook?ssl=require&sslrootcert=/certs/ca.crt
```

**Rationale**: Q7:A+B — conservative pool matches single-user dev load; `pool_pre_ping` adds resilience to Postgres restarts; `ssl=prefer` is the MVP TLS exception documented in NFR-U1-SEC-05.

**NFR**: NFR-U1-REL-01, NFR-U1-SEC-05.

**Dependencies**: `asyncpg`, `sqlalchemy[asyncio]`.

---

### TS-U1-06 — Health endpoints: `/health/live` + `/health/ready`

**Decision**: Two unauthenticated endpoints on the FastAPI router (no JWT dependency):

```
GET /health/live   → 200 {"status": "alive"}
GET /health/ready  → 200 {"status": "ready", "db": "ok", "redis": "ok"}
                   → 503 {"status": "not_ready", "db": "...", "redis": "..."}
```

Readiness checks:
- **Postgres**: `await session.execute(text("SELECT 1"))` with `connect_timeout=2` on a fresh connection (not from the pool, to avoid masking pool exhaustion)
- **Redis**: `await redis_client.ping()` with `socket_connect_timeout=2`

**Cross-unit update (X-U1-01)**: `infra/docker-compose.yml` MUST be updated from:
```yaml
test: ["CMD", "curl", "-f", "http://localhost:8000/health"]
```
to:
```yaml
test: ["CMD", "curl", "-f", "http://localhost:8000/health/ready"]
```
This is a required correction to the U5 Code Generation output.

**Rationale**: Q8:C — live/ready split follows Kubernetes convention; useful even in Compose because it lets operators distinguish "process alive but DB is down" from "process crashed." The `depends_on: condition: service_healthy` chain in Compose should use `/health/ready`.

**NFR**: NFR-U1-REL-02.

**Dependencies**: `aioredis` or `redis[asyncio]` (already needed for job enqueuing).

---

### TS-U1-07 — PBT split: `testcontainers-python` for integration CI

**Decision**: The integration CI job uses `testcontainers-python` to provision a real Postgres 17 (with pgvector) and Redis 7 container per test session. The fast CI job uses FastAPI's dependency injection to mock DB sessions for pure-logic PBTs.

```python
# integration conftest.py
@pytest.fixture(scope="session")
def postgres_container():
    with PostgresContainer("pgvector/pgvector:pg17") as pg:
        yield pg.get_connection_url()

@pytest.fixture(scope="session")
def redis_container():
    with RedisContainer("redis:7-alpine") as r:
        yield r.get_client()
```

Hypothesis settings for both profiles: `@settings(max_examples=50, deadline=None)` — `deadline=None` avoids flaky deadline failures on DB-touching tests.

**Rationale**: Q9:B — real containers for DB-touching PBTs ensure GIN index plans, transaction semantics, and trigger behaviour match production. `testcontainers` avoids requiring a pre-existing DB in CI — the container is ephemeral.

**NFR**: NFR-U1-TST-01.

**Dependencies**: `testcontainers[postgres,redis]`, `pytest-asyncio`, `hypothesis`.

---

### TS-U1-08 — Performance benchmarking: `pytest-benchmark`

**Decision**: Endpoint latency benchmarks (NFR-U1-PERF-01) use `pytest-benchmark` with a fixed seeded dataset. Fixture produces a 500-recipe DB state before the benchmark suite runs.

```python
# perf conftest.py
@pytest.fixture(scope="session", autouse=True)
def seeded_500_recipes(postgres_container):
    # Insert 500 APPROVED recipes via Alembic-migrated schema
    ...
```

Gate assertion in CI (no `--benchmark-autosave` needed — just check against the declared budget):
```python
def test_browse_latency(benchmark, client):
    result = benchmark(client.get, "/api/recipes")
    stats = benchmark.stats
    assert stats["mean"] + 2 * stats["stddev"] <= 0.200  # 200 ms
```

**Rationale**: Q1:A — consistent with U0's `mean + 2σ` budget convention (NFR-U0-PERF-01). Runs in the **integration CI job** (requires the seeded DB — same job as DB-touching PBTs). Note: the budgets are "latency budgets" (not p99), matching the `mean + 2σ` measurement method. See nfr-requirements.md NFR-U1-PERF-01 for the naming rationale.

**NFR**: NFR-U1-PERF-01.

**Dependencies**: `pytest-benchmark`.

---

### TS-U1-09 — Scan image streaming: `FileResponse` / `StreamingResponse`

**Decision**: `GET /api/recipes/{id}/scans/{scan_id}` uses FastAPI's `FileResponse` when the storage path is a local file. For future cloud storage (presigned URLs or streaming from object storage), the handler would switch to `StreamingResponse` with chunked reads.

MIME type is stored at upload time in `recipe_scans` as a `mime_type VARCHAR(100)` column (add to the schema — not yet in domain-entities.md, flagged here for U1 Code Generation to add). `FileResponse` uses this value for `Content-Type`.

**Note**: `recipe_scans` schema amendment needed — add `mime_type VARCHAR(100) NOT NULL` column. This is a minor domain-entities update, not an NFR Design concern.

**Rationale**: Q10:A — U1 streaming enforces auth (JWT) and IDOR check (scan belongs to recipe) before any bytes are sent. No extra infra (no Nginx, no object storage). `FileResponse` is non-blocking in FastAPI's async context.

**NFR**: NFR-U1-ARC-01, SECURITY-08.

**Dependencies**: None (FastAPI built-in).

---

## Cross-Unit Obligations from this stage

| ID | Description | Consumer unit |
|---|---|---|
| X-U1-01 | Update `infra/docker-compose.yml` backend-api healthcheck to probe `/health/ready` instead of `/health` | U5 (correction to Code Generation output) |
| X-U1-02 | `recipe_scans` schema needs `mime_type VARCHAR(100) NOT NULL` — **applied immediately** to `domain-entities.md` Section 1.4 and `RecipeScanOrm`; no longer deferred | Resolved |
| X-U1-03 | `shared_contracts` needs `MAX_PAYLOAD_BYTES = 1_048_576` (1 MB) constant — used by U1 body-size middleware per X-NFRD-01 | U0 amendment (if not yet added) |

---

## Middleware Stack Order

FastAPI middleware is applied in **LIFO order** — the last `app.add_middleware()` call wraps outermost. To achieve the intended request flow (SecurityHeaders → RequestId → CORS → BodySize → routing), add middleware in the **reverse** order:

```python
# backend_api/main.py
# Add in this exact order — FastAPI reverses: last-added runs first (outermost)

app.add_middleware(BodySizeMiddleware, max_bytes=MAX_PAYLOAD_BYTES)
# ↑ innermost wrapper — runs last on request, first on response

app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
    allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
)

app.add_middleware(RequestIdMiddleware)
# reads/generates X-Request-ID, binds to structlog context

app.add_middleware(SecurityHeadersMiddleware)
# ↑ outermost wrapper — runs first on request, last on response
# sets security headers on EVERY response including CORS preflight and error responses
```

**Effective request flow** (outermost → innermost):
```
SecurityHeadersMiddleware → RequestIdMiddleware → CORSMiddleware → BodySizeMiddleware → FastAPI routing
```

**Why this order matters**:
- `SecurityHeadersMiddleware` outermost ensures headers are set even on short-circuit responses (CORS preflight 200, oversized body 413, 500 errors).
- `RequestIdMiddleware` before `CORSMiddleware` ensures `request_id` is available in the structlog context for all log lines, including CORS rejections.
- `BodySizeMiddleware` innermost ensures body enforcement is the last gate before routing — all outer middleware have already had a chance to short-circuit (e.g., CORS preflight never reaches body reads).
- Rate limiting (`slowapi`) and JWT validation live in FastAPI `Depends()`, not middleware, so they run after routing resolves and are not affected by middleware order.
