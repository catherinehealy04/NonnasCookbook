# U1 Backend API — NFR Requirements Plan

**Unit**: U1 Backend API (`backend-api/`)
**Stage**: NFR Requirements
**Extensions active**: Security Baseline (full), Property-Based Testing (full)

**Already decided** (no questions needed):
- FastAPI + async SQLAlchemy (asyncpg) + PostgreSQL 17 + Redis — from application design
- Argon2id password hashing — from functional design BR-AUTH-02
- HS256 JWTs, 8-hour access-only — from functional design BR-AUTH-01
- U2/U3 get read-only DB DSN from U5 — from BR-ARCH-01
- Alembic migrations via dedicated `migrations` Compose service — from U5 infrastructure design
- Structured logging must include `request_id` and `correlation_id` — from BR-MIRROR-03, BR-MIRROR-06

---

## Instructions

Fill in each `[Answer]:` tag. X + description if none fit.

---

## SECTION 1 — API Response-Time Targets (Performance)

### Question 1
What response-time targets should U1 enforce for its main public endpoints? These targets determine whether latency regressions are caught in CI via `pytest-benchmark` or treated as informational only.

A) **Soft targets, CI-measured against a seeded 500-recipe DB**:
   - Browse `GET /api/recipes` (no FTS): ≤ 200 ms p99
   - Search `GET /api/search?q=...` (FTS with `search_vector`): ≤ 500 ms p99
   - Recipe detail `GET /api/recipes/{id}`: ≤ 100 ms p99
   - Meal plan status poll `GET /api/meal-plans/{id}`: ≤ 100 ms p99

   Failed benchmarks break the CI build (same approach as U0 PERF-01). *(Recommended — gives concrete regression gates without overkill tooling; a 500-recipe fixture is realistic.)*

B) **No formal targets** — "should feel fast" is sufficient for a small private family app on localhost.

C) **Hard SLOs with external monitoring** — set up Prometheus + Grafana (U5 does not currently include these) and alert on p99 > threshold.

X) Other (please describe after [Answer]: tag below)

[Answer]: A

---

## SECTION 2 — Request Body Size Limits (Security + Performance)

### Question 2
Two separate limits need to be set for U1. What should they be?

**Part A — JSON API payload limit** (applies to all non-upload `POST`/`PATCH` endpoints):

The global `MAX_PAYLOAD_BYTES` from `shared_contracts` (U0 X-NFRD-01) applies here. What is a sensible value?

- `1 MB` (recommended — generous for any JSON request body; a `RecipePatchRequest` with 50 ingredients in full detail is ≈ 20 KB)
- `10 MB` (overly generous for a JSON-only endpoint; invites abuse)
- Defer to whatever U0 decides for `MAX_PAYLOAD_BYTES`

**Part B — File upload limit** (applies to `POST /api/recipes/upload` multipart only):

- `50 MB` total request size, max 10 files per upload *(Recommended — covers iPhone photos at 3–5 MB each; a 10-page multi-scan recipe = ≈40 MB worst case; PDF scans are typically smaller)*
- `20 MB` — tight for multi-page PDF scans
- `100 MB` — generous headroom

A) JSON payload: 1 MB — aligns with `MAX_PAYLOAD_BYTES`; Upload: 50 MB total, max 10 files *(Recommended)*
B) JSON payload: 1 MB; Upload: 20 MB total, max 5 files
C) JSON payload: 10 MB; Upload: 100 MB total, no file count limit
X) Other combination (please describe)

[Answer]: A

---

## SECTION 3 — CORS Configuration (Security)

### Question 3
The Security Baseline (SECURITY-08) requires that CORS never uses wildcard origins on authenticated endpoints. Which CORS strategy should U1 use?

A) **Explicit allowlist via env var** — FastAPI `CORSMiddleware` reads `CORS_ORIGINS` from the environment (e.g., `http://localhost:4200` for Angular dev server). Set in `infra/.env`. Production sets it to the actual deployed frontend origin. `allow_credentials=True`, no wildcard. *(Recommended — satisfies SECURITY-08, survives domain changes via config, zero code change for prod.)*

B) **Hardcoded localhost-only** — `allow_origins=["http://localhost:4200"]` in code. Works for local dev but requires a code change to deploy elsewhere.

C) **No CORS** — serve the Angular frontend and FastAPI from the same origin via an Nginx reverse proxy (add Nginx to U5 Compose). Single origin, no CORS headers needed.

X) Other (please describe after [Answer]: tag below)

[Answer]: A

---

## SECTION 4 — HTTP Security Headers (Security)

### Question 4
The Security Baseline (SECURITY-04) requires HTTP security headers on all endpoints serving HTML. U1 is an API (no HTML), but security headers on API responses are still good practice and required by the extension. Which approach?

A) **FastAPI middleware sets headers on all responses**:
   - `X-Content-Type-Options: nosniff`
   - `X-Frame-Options: DENY`
   - `Referrer-Policy: strict-origin-when-cross-origin`
   - `Cache-Control: no-store` (prevents sensitive API responses being cached)
   - No `Content-Security-Policy` or `Strict-Transport-Security` on the API (CSP is for HTML; HSTS belongs on the TLS terminator, not the app server)

*(Recommended — satisfies the security extension for an API; CSP and HSTS correctly deferred to the reverse proxy layer.)*

B) **Full set including CSP and HSTS** — adds `Content-Security-Policy: default-src 'self'` and `Strict-Transport-Security: max-age=31536000`. HSTS on a plain-HTTP app server is meaningless (only meaningful over TLS), but it does no harm.

C) **No security headers** — rely on the frontend's headers or a future reverse proxy.

X) Other (please describe after [Answer]: tag below)

[Answer]: A

---

## SECTION 5 — Login Brute-Force Protection (Security)

### Question 5
`POST /api/auth/login` accepts email + password. Should U1 protect it against brute-force attempts?

A) **No rate limiting at MVP** — Small private app, single-digit users, running locally behind Compose network. Document as a post-MVP concern. *(Recommended for the current use case — family app with no public internet exposure at MVP.)*

B) **In-process rate limiting** — `slowapi` (FastAPI rate-limit middleware): max 5 failed login attempts per email per 15-minute window, then `429 Too Many Requests`. No Redis dependency; resets on restart.

C) **Redis-backed rate limiting** — Same 5/15-min limit but persisted in Redis; survives U1 container restarts. Requires a `slowapi` + Redis backend or a custom counter.

X) Other (please describe after [Answer]: tag below)

[Answer]: B

---

## SECTION 6 — Structured Logging (Security + Observability)

### Question 6
The Security Baseline (SECURITY-03) requires structured logging with timestamp, correlation/request ID, log level, and message, with sensitive data excluded. How should U1 implement this?

A) **`structlog` with JSON output** — JSON log lines in production; human-readable colour output in dev (via `structlog` `ConsoleRenderer`). Log level configurable via `LOG_LEVEL` env var (default: `INFO`). Every log line carries `request_id` (from `X-Request-ID` middleware) and `correlation_id` (from job context when inside a callback). `password`, `token`, `access_token`, `authorization` field names are stripped by a `structlog` processor. *(Recommended — minimal lines of config, easy to forward to Loki/CloudWatch later, satisfies SECURITY-03.)*

B) **stdlib `logging` + JSON formatter** — `python-json-logger` package. Simpler; no structlog dep. Fewer processors available for automatic field filtering.

C) **Plain text logging** — simplest, but fails SECURITY-03 (no structured fields for correlation ID).

X) Other (please describe after [Answer]: tag below)

[Answer]: A

---

## SECTION 7 — Database Connection Pool and TLS (Reliability + Security)

### Question 7
Two related decisions:

**Part A — SQLAlchemy async pool settings**:

A) `pool_size=5, max_overflow=10, pool_timeout=30, pool_pre_ping=True, pool_recycle=3600` *(Recommended — conservative defaults for a dev-scale app; `pool_pre_ping` detects stale connections after DB restarts)*
B) `pool_size=10, max_overflow=20` — more concurrent query capacity; probably overkill for a single-user local app
C) No pool configuration — use SQLAlchemy defaults

**Part B — DB connection TLS** (Security Baseline SECURITY-01 requires encryption in transit):

The Security Baseline requires TLS for all data store connections. At MVP (local Compose network), Postgres does not expose a TLS port externally. Options:

A) **TLS within Compose via self-signed cert** — configure Postgres to require `sslmode=require` inside the Compose network. Adds cert management overhead for a local-only setup.
B) **Document exception** — local Compose network is encrypted at the OS loopback/bridge level; no external exposure; explicitly document that `sslmode=prefer` is used at MVP and TLS is required for any non-local deployment. *(Recommended — pragmatic for a localhost-only MVP; document the exception formally per SECURITY-01 guidance.)*
C) **`sslmode=disable`** — explicitly disable TLS; simplest but non-compliant with SECURITY-01.

Which combination?

A+A) Pool conservative defaults + TLS with self-signed cert (full SECURITY-01 compliance)
A+B) Pool conservative defaults + documented TLS exception for localhost *(Recommended)*
B+B) Larger pool + documented exception

[Answer]: A+B

---

## SECTION 8 — Health Check Endpoint (Reliability + Observability)

### Question 8
U5 already defines a Compose `healthcheck:` for U1 using an HTTP probe. What should `GET /health` return, and what should it actively check?

A) **Active dependency probe** — `GET /health` returns `200 {"status": "ok", "db": "ok", "redis": "ok"}` after issuing a `SELECT 1` to Postgres and a `PING` to Redis. Returns `503` with `{"status": "degraded", "db": "error", "redis": "ok"}` (or similar) if a dependency fails. This is what Compose's `healthcheck:` uses. *(Recommended — makes Compose dependency chains (`depends_on: condition: service_healthy`) meaningful; lets ops distinguish U1-down from DB-down.)*

B) **Liveness only** — `GET /health` returns `200 {}`. No dependency probes. Compose health check passes as long as the FastAPI process is alive.

C) **Two endpoints** — `GET /health/live` (liveness, no deps) and `GET /health/ready` (readiness, full probe). Kubernetes-style split; overkill for a Compose-only setup at MVP.

X) Other (please describe after [Answer]: tag below)

[Answer]: C

---

## SECTION 9 — PBT CI Profile and Hypothesis Settings (Testing)

### Question 9
The PBT extension (full) requires property-based tests (PBT-04..06 and PBT-U1-01..09). Which CI profile and `max_examples` count should they run in?

A) **Fast CI profile, max_examples=50 for all PBTs** — runs on every push; keeps CI wall time short; uses the same `@settings(max_examples=50)` as U0's fast profile. PBT-U1-09 (FTS trigger) and PBT-U1-03..07 (DB-touching) run in the fast profile against a test Postgres instance (Docker-in-Docker or a testcontainers setup). *(Recommended — consistent with U0 CI strategy; 50 examples is enough to catch most generator-driven edge cases; nightly can run larger counts.)*

B) **Split: in-memory PBTs in fast CI (max_examples=50); DB-touching PBTs in separate integration CI job** — cleaner separation but adds a second job and more CI config.

C) **All PBTs in nightly only** — max_examples=500+; fast CI has no PBTs. Risk: PBT regressions are not caught until nightly.

X) Other (please describe after [Answer]: tag below)

[Answer]: B

---

## SECTION 10 — Scan Image Serving (Architecture + Security)

### Question 10
The frontend needs to display scan images stored in the local Docker volume. How should U1 expose them?

A) **U1 streams via authenticated endpoint** — `GET /api/recipes/{id}/scans/{scan_id}` reads the file from the storage volume and streams it to the client. Requires valid JWT (BR-AUTH-03); admin or viewer may view scans of any APPROVED recipe. Returns `Content-Type` based on original file type. *(Recommended — no extra infra; auth is enforced; no direct volume access from frontend.)*

B) **Mount volume into Nginx and serve as static files** — add an Nginx container to U5 that serves `/scans/` directly. Faster than streaming through FastAPI but exposes files without auth check (anyone who guesses the path can access scans). Not compatible with the security baseline (SECURITY-08 object-level authorization).

C) **No scan image display at MVP** — admin reviews using the original physical recipe; frontend only shows extracted text content. Defer image display to post-MVP.

X) Other (please describe after [Answer]: tag below)

[Answer]: A

---

## Next Steps

Once all answers are filled in, I will:
1. [x] Validate for contradictions
2. [x] Generate:
   - [x] `aidlc-docs/construction/U1-backend-api/nfr-requirements/nfr-requirements.md`
   - [x] `aidlc-docs/construction/U1-backend-api/nfr-requirements/tech-stack-decisions.md`
