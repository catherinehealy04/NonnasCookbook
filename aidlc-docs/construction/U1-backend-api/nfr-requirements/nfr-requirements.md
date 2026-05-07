# U1 Backend API — NFR Requirements

This document is the canonical non-functional specification for the U1 Backend API. Every requirement is testable; every requirement names its measurement point. Tech-stack decisions that flow from these NFRs live in `tech-stack-decisions.md`.

NFRs are organised by quality attribute. Each requirement has an ID (`NFR-U1-<area>-<n>`), a statement, a measurement, an acceptance threshold, and a stage gate.

Extensions active: **Security Baseline (full)**, **Property-Based Testing (full)**. Security compliance summary appears at the end of this document.

---

## 1. Performance (Q1:A)

### NFR-U1-PERF-01 — API endpoint response-time targets

**Statement**: The following latency budgets apply to U1's main public endpoints, measured against a seeded database of 500 APPROVED recipes (realistic scale for this project). Failed benchmarks break the CI build.

| Endpoint | Method | Latency budget | Measurement fixture |
|---|---|---|---|
| `GET /api/recipes` (browse, no FTS, no filters) | Browse | ≤ 200 ms | 500-recipe seed, page_size=20 |
| `GET /api/search?q=pasta` (FTS via `search_vector`) | Search | ≤ 500 ms | Same seed, FTS query hitting ≥10 results |
| `GET /api/recipes/{id}` (detail, APPROVED recipe) | Detail | ≤ 100 ms | Random APPROVED recipe from seed |
| `GET /api/meal-plans/{id}` (status poll, PENDING plan) | Poll | ≤ 100 ms | Plan row with no plan_data |

**Measurement**: `pytest-benchmark` suite in `backend_api/tests/perf/test_endpoint_latency.py`. Each endpoint is exercised via `httpx.AsyncClient` against a test FastAPI app backed by a seeded test database. Benchmark reports `mean + 2σ` per U0's established convention (NFR-U0-PERF-01). The gate asserts `mean + 2 * stddev <= budget`. The budgets are named "latency budgets" (not "p99") because `mean + 2σ` is a regression-detection threshold, not a true percentile — see NFR-U0-PERF-01 for the rationale on this convention.

**Stage gate**: Performance benchmarks run in the **integration CI job** (requires the 500-recipe seeded database). Exceeding budget is a build-break.

**Exclusions**: Upload (`POST /api/recipes/upload`), meal-plan generation (`POST /api/meal-plans`), and internal callbacks are excluded — their latency is bounded by I/O (storage write, Redis enqueue) not application logic, and those operations are benchmarked at the integration level.

### NFR-U1-PERF-02 — FTS does not degrade with recipe count

**Statement**: FTS query latency MUST scale sub-linearly with the number of APPROVED recipes (i.e., the `search_vector` GIN index is used, not a sequential scan).

**Measurement**: Integration test that runs `EXPLAIN (ANALYZE, FORMAT JSON) SELECT ...` for the FTS query and asserts `Index Scan` or `Bitmap Index Scan` on `idx_recipes_search_vector` is present in the plan.

**Stage gate**: Integration CI job.

---

## 2. Security (Q2:A — Q5:B — Q7:A+B — Q3:A — Q4:A)

### NFR-U1-SEC-01 — Request body size limits (SECURITY-05)

**Statement**:
- **JSON API endpoints**: All non-upload endpoints (POST/PATCH bodies) MUST reject requests larger than `MAX_PAYLOAD_BYTES` (1 MB, defined in `shared_contracts` per U0 X-NFRD-01). FastAPI body-size middleware reads this constant directly; no local copy.
- **File upload endpoint**: `POST /api/recipes/upload` MUST reject requests where total multipart size exceeds 50 MB, or where the number of uploaded files exceeds 10.

**Measurement**: Integration tests posting oversized bodies to both endpoint types and asserting `413 Request Entity Too Large` or `422 VALIDATION_ERROR` as appropriate.

**Stage gate**: Integration CI job.

### NFR-U1-SEC-02 — CORS restricted to explicit allowlist (SECURITY-08)

**Statement**: FastAPI `CORSMiddleware` MUST read allowed origins from the `CORS_ORIGINS` environment variable (comma-separated list). No wildcard (`*`) origin is permitted on any endpoint. `allow_credentials=True` requires an explicit origin list (FastAPI enforces this — `*` + credentials is rejected at framework level).

Default value in `.env.example`: `http://localhost:4200` (Angular dev server).

**Measurement**: Unit test asserting that a request with `Origin: http://malicious.example.com` does not receive `Access-Control-Allow-Origin` in the response; a request from the configured origin does.

**Stage gate**: Fast CI job.

### NFR-U1-SEC-03 — API security headers on all responses (SECURITY-04)

**Statement**: A FastAPI middleware MUST set the following headers on every response (public and internal):

| Header | Value |
|---|---|
| `X-Content-Type-Options` | `nosniff` |
| `X-Frame-Options` | `DENY` |
| `Referrer-Policy` | `strict-origin-when-cross-origin` |
| `Cache-Control` | `no-store` |

`Content-Security-Policy` and `Strict-Transport-Security` are NOT set by U1 — CSP is irrelevant for a JSON API; HSTS belongs on the TLS terminator, not the app server.

**Measurement**: Unit test asserting all four headers are present on a sample response from a public and an internal endpoint.

**Stage gate**: Fast CI job.

**Security extension note**: SECURITY-04 is satisfied for an API context. The rule targets HTML-serving endpoints; U1 serves no HTML. The four headers above are the applicable subset for a JSON API.

### NFR-U1-SEC-04 — Login rate limiting (SECURITY-08) (Q5:B)

**Statement**: `POST /api/auth/login` MUST enforce in-process rate limiting via `slowapi`:
- Limit: **5 failed login attempts per email address per 15-minute window**
- On limit exceeded: `429 Too Many Requests` with `Retry-After` header
- Counter resets on successful login (not just on window expiry)
- Counter is stored in-process (not Redis); resets on U1 container restart — acceptable for MVP

`POST /api/auth/login` IS subject to the standard 1 MB body-size middleware cap — it is not excluded. The login request body is tiny (email + password, well under 1 KB), so the cap is never reached in practice; however, excluding it would leave a gap in the defence-in-depth body-size policy. The rate limiter is an independent, additional layer of protection.

**Measurement**: Integration test: 5 failed login attempts with the same email → 6th attempt returns 429; successful login resets the counter.

**Stage gate**: Integration CI job.

### NFR-U1-SEC-05 — Database connection TLS exception documented (SECURITY-01)

**Statement**: At MVP, the asyncpg DSN uses `ssl=prefer` (equivalent to `sslmode=prefer`). The Compose internal network (bridge driver) provides OS-level isolation — Postgres is not exposed on the host. This is a documented exception to SECURITY-01 (encryption in transit).

**Documented exception**:
- **Scope**: localhost Compose network only
- **Risk**: Traffic between U1 container and Postgres container is not encrypted in transit within the Docker bridge network
- **Mitigations**: Postgres port is not published to the host; only services on the `backend` Docker network can reach it
- **Requirement**: Any non-localhost deployment (VPS, cloud) MUST set `ssl=require` in the DSN and provide a valid CA cert

**Measurement**: `.env.example` documents both the MVP value (`ssl=prefer`) and the production requirement (`ssl=require`). Infrastructure runbook in `infra/DEPLOY.md` includes a TLS checklist item.

**Stage gate**: Pre-deployment checklist; not a CI test at MVP.

### NFR-U1-SEC-06 — Sensitive data never logged (SECURITY-03 + SECURITY-09)

**Statement**: The `structlog` processor chain MUST strip the following field names from every log event before emission: `password`, `password_hash`, `token`, `access_token`, `refresh_token`, `authorization`, `x-internal-token`, `jwt`.

No exception handler or log call MUST emit a Python stack trace to the HTTP response body in production (`DEBUG=false`). Stack traces go to the log only; error responses return the `ErrorResponse` shape (BR-MIRROR-01, BR-MIRROR-09 — a new rule to be added to business-rules.md at NFR Design).

**Measurement**: PBT: for every error response, the response body MUST NOT contain `Traceback` or `File "`. Unit test: structlog test output does not contain the stripped field names when they are present in the input event.

**Stage gate**: Fast CI job.

---

## 3. Reliability (Q7:A+B — Q8:C)

### NFR-U1-REL-01 — Database connection pool settings

**Statement**: SQLAlchemy async engine MUST be configured with:

| Parameter | Value | Rationale |
|---|---|---|
| `pool_size` | 5 | Appropriate for a single-container, low-concurrency dev app |
| `max_overflow` | 10 | Allows burst to 15 total connections |
| `pool_timeout` | 30 s | Time to wait for a connection before raising `TimeoutError` |
| `pool_pre_ping` | True | Issues `SELECT 1` before handing a connection from the pool — detects stale connections after Postgres restarts |
| `pool_recycle` | 3600 s | Forces connection renewal every hour; prevents silent socket closure by the OS or Postgres `tcp_keepalives_idle` |

**Measurement**: Integration test: stop and restart the Postgres container while U1 is running; subsequent request within the pool_recycle window MUST succeed (not return 500 due to a stale connection).

**Stage gate**: Integration CI job.

### NFR-U1-REL-02 — Live and ready health endpoints (Q8:C)

**Statement**: U1 MUST expose two health endpoints, JWT-free (no auth required):

**`GET /health/live`** — Liveness probe. Returns `200 {"status": "alive"}` if the FastAPI process is running. No dependency checks. Used by operators to determine if the process needs restarting.

**`GET /health/ready`** — Readiness probe. Returns:
- `200 {"status": "ready", "db": "ok", "redis": "ok"}` if both dependencies are healthy.
- `503 {"status": "not_ready", "db": "error"|"ok", "redis": "error"|"ok"}` if either dependency fails.

Checks performed:
- Postgres: `SELECT 1` via a short-timeout connection from the pool (`connect_timeout=2s`)
- Redis: `PING` command via the async Redis client (`socket_connect_timeout=2s`)

**Cross-unit obligation (X-U1-01)**: U5's `docker-compose.yml` healthcheck for the `backend-api` service MUST be updated from the previously generated `/health` path to `/health/ready`. The `backend-api` healthcheck in `infra/docker-compose.yml` needs:
```yaml
healthcheck:
  test: ["CMD", "curl", "-f", "http://localhost:8000/health/ready"]
```

**Measurement**: Integration tests:
1. Both deps healthy → `GET /health/ready` returns 200.
2. Postgres stopped → `GET /health/ready` returns 503 with `"db": "error"`.
3. Redis stopped → `GET /health/ready` returns 503 with `"redis": "error"`.
4. `GET /health/live` always returns 200 while the process is running.

**Stage gate**: Integration CI job.

---

## 4. Observability (Q6:A)

### NFR-U1-OBS-01 — Structured JSON logging with field masking (SECURITY-03)

**Statement**: U1 MUST use `structlog` with the following configuration:

**Production** (`LOG_FORMAT=json`, default):
- Every log event serialised as a JSON object on stdout
- Fields present on every line: `timestamp` (ISO 8601), `level`, `logger`, `message`, `request_id`, `correlation_id` (when in a job context), `event`
- Sensitive fields stripped by processor: `password`, `password_hash`, `token`, `access_token`, `authorization`, `x-internal-token`

**Development** (`LOG_FORMAT=console`, set in `.env`):
- `structlog.ConsoleRenderer` for human-readable coloured output
- Same field stripping applies

**Log level**: configurable via `LOG_LEVEL` env var (default: `INFO`; `DEBUG` enables SQLAlchemy query logging; `WARNING` for CI noise reduction).

**Measurement**: Unit test using `structlog`'s `CapturingLogger` test helper: event containing `{"password": "secret123"}` → emitted log JSON does not contain `secret123`. Unit test: every log line from a test request contains `request_id`.

**Stage gate**: Fast CI job.

---

## 5. Testing (Q9:B — PBT Split)

### NFR-U1-TST-01 — Property-based test CI split

**Statement**: U1's PBT suite is split across two CI jobs based on database dependency:

**Fast CI job** (`max_examples=50`, runs on every push):
- PBT-04 — Every non-2xx response validates as `ErrorResponse`
- PBT-05 — `ErrorCode → HTTP status` mapping
- PBT-06 — Public DTO responses validate as `PublicResponse[T]`
- PBT-U1-01 — `StatusMachine` transition table (pure logic, no DB)
- PBT-U1-02 — `reprocessing_count` invariant (pure logic, no DB)
- PBT-U1-08 — `/start` state response table (mocked DB via dependency injection)
- NFR-U1-SEC-02 (CORS header) — fast unit test

**Integration CI job** (`max_examples=50`, runs on push to `main` and on PRs; uses `testcontainers-python` to spin up a real Postgres + Redis):
- PBT-U1-03 — Soft-delete visibility (requires real DB for index behaviour)
- PBT-U1-04 — `is_favourited` LEFT JOIN correctness (real DB)
- PBT-U1-05 — Idempotency deduplication (real DB, transaction semantics)
- PBT-U1-06 — `RecipePatchRequest` partial update semantics (real DB)
- PBT-U1-07 — Pre-approval validation gate (real DB)
- PBT-U1-09 — FTS trigger coverage for JSONB ingredient shapes (real DB + `EXPLAIN`)
- NFR-U1-PERF-01 benchmarks
- NFR-U1-REL-01 pool resilience test
- NFR-U1-REL-02 health endpoint dependency probes

**Rationale for split**: In-memory PBTs should not be blocked waiting for a container to spin up. DB-touching PBTs need real transaction semantics (concurrent inserts, advisory locks, GIN index plans) that cannot be reliably mocked. The split keeps the push-feedback loop short while ensuring database-level correctness is still tested automatically on every merge.

**Stage gate**: Fast CI job and integration CI job both required for merge.

---

## 6. Architecture (Q10:A)

### NFR-U1-ARC-01 — Scan images served via authenticated endpoint

**Statement**: Scan images MUST be served by U1 at `GET /api/recipes/{id}/scans/{scan_id}`. The endpoint:
- Requires a valid JWT (`BR-AUTH-03`)
- Verifies that `scan_id` belongs to `recipe_id` (IDOR protection — SECURITY-08)
- Reads the file from the storage volume at `recipe_scans.storage_path` and streams it via `FileResponse` or `StreamingResponse`
- Sets `Content-Type` from the original MIME type stored at upload time
- Returns `404 NOT_FOUND` if the scan does not exist or does not belong to the recipe

**Measurement**: Integration test asserting that a valid JWT returns the file bytes; an invalid JWT returns 401; a `scan_id` from a different recipe returns 404.

**Stage gate**: Integration CI job.

---

## 7. Security Extension Compliance Summary

| Rule | Status | Notes |
|---|---|---|
| SECURITY-01 (Encryption at rest/in transit) | **Documented exception** | Local Compose network: `ssl=prefer` at MVP; `ssl=require` mandated for any non-local deployment. See NFR-U1-SEC-05. |
| SECURITY-02 (Access logging on intermediaries) | **N/A** | No load balancer, API gateway, or CDN at MVP. Compose internal network. |
| SECURITY-03 (Application-level logging) | **Compliant** | `structlog` JSON logging with sensitive field masking. See NFR-U1-OBS-01. |
| SECURITY-04 (HTTP security headers) | **Compliant** | API-appropriate set: nosniff, X-Frame-Options, Referrer-Policy, Cache-Control. CSP/HSTS deferred to reverse proxy layer. See NFR-U1-SEC-03. |
| SECURITY-05 (Input validation) | **Compliant** | Pydantic v2 on all inputs; body size caps on all endpoints; parameterized queries via SQLAlchemy ORM (no raw SQL concatenation). See NFR-U1-SEC-01. |
| SECURITY-06 (Least-privilege access) | **Compliant** | U2/U3 have read-only DB DSN (BR-ARCH-01 + U5 Compose config). Admin-only routes guarded by `require_admin` dependency (BR-AUTH-05). Users can only access their own meal plans (BR-MEAL-02). |
| SECURITY-07 (Restrictive network config) | **N/A** | Covered in U5 NFR Design (DP-U5-SEC-01). Docker Compose internal network; Postgres and Redis ports not published to host. |
| SECURITY-08 (Application-level access control) | **Compliant** | All endpoints require JWT except `/api/auth/login` and `/api/register`. CORS explicit allowlist (no wildcard). Object-level auth: meal plans filtered by `user_id`; scans verified against `recipe_id`; admin-only routes role-checked. Rate limiting on login (NFR-U1-SEC-04). |
| SECURITY-09 (Hardening) | **Compliant** | No stack traces in HTTP error responses. Structlog masks secrets. No default credentials (all from `.env`). |
| SECURITY-10 (Supply chain) | **N/A at this stage** | Lock file (`requirements.lock` or `pyproject.toml` with pinned deps) and vulnerability scanning are code-generation and CI concerns — will be addressed in U1 Code Generation. |
| SECURITY-11 (Secure design) | **Compliant** | Security addressed from functional design: JWT auth, RBAC, idempotency, audit logging, state machine validation. |
