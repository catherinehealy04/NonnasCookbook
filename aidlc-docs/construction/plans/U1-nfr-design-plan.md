# U1 Backend API — NFR Design Plan

**Unit**: U1 Backend API (`backend-api/`)
**Stage**: NFR Design
**Extensions active**: Security Baseline (full), Property-Based Testing (full)

**Already decided** (no questions needed — carried from NFR Requirements):
- Middleware stack: SecurityHeaders → RequestId → CORS → BodySize (LIFO add_middleware order in TS-U1-09)
- `structlog` with JSON/console renderer, `LOG_FORMAT` env var, sensitive field stripping
- `slowapi` in-process rate limiting on login (5 failed attempts / 15 min)
- SQLAlchemy pool: size=5, max_overflow=10, pool_pre_ping=True, pool_recycle=3600
- `/health/live` + `/health/ready` endpoints (NFR-U1-REL-02)
- PBT split: fast CI (in-memory) + integration CI (DB-touching, testcontainers)
- Idempotency: SELECT FOR UPDATE + INSERT in one transaction (BR-IDEM-01)
- Exception handlers: three separate handlers for `RequestValidationError`, `HTTPException`, `Exception` (BR-MIRROR-01, functional design)
- Embedding refresh enqueue failure: non-blocking / log warning (BR-APPROVE-03)

Four design decisions remain genuinely open. Each is a narrow implementation choice that affects code structure but not architecture.

---

## Instructions

Fill in each `[Answer]:` tag. X + description if none fit.

---

## SECTION 1 — Rate Limiter Key: Email vs. Client IP

### Question 1
NFR-U1-SEC-04 specifies "5 failed login attempts per email address per 15-minute window." However, `slowapi`'s key function receives the FastAPI `Request` object — it runs **before** the request body is parsed by FastAPI's Pydantic layer. Reading the async body inside a key function is possible (`await request.body()`), but it consumes the body stream, so FastAPI can't read it a second time in the handler unless it is buffered on `request.state`.

Which key strategy should the rate limiter use?

A) **Client IP address** (`request.client.host`) — simple, no body-buffering required, standard practice for login rate limiting. Limitation: behind a NAT or shared-IP environment all users share the same bucket; not a concern for a single-household private app. *(Recommended — avoids body-stream complexity; adequate for MVP use case.)*

B) **Email from body, with body buffering** — `RequestIdMiddleware` (or a dedicated `BodyBufferMiddleware`) reads and caches `request.body()` on `request.state.body` before `slowapi` runs; the key function parses the JSON to extract `email`. Adds complexity but keys on the actual user identifier.

C) **Both** — key on `f"{ip}:{email}"`. Requires body buffering (same complexity as B); more precise for shared-IP households.

X) Other (please describe after [Answer]: tag below)

[Answer]: A

---

## SECTION 2 — DB Readiness Check Connection Source

### Question 2
`GET /health/ready` must probe Postgres with `SELECT 1`. The design choice is which connection to use for this probe:

A) **Fresh connection outside the pool** — open a new asyncpg connection directly (not from the SQLAlchemy pool) with a 2-second timeout, run `SELECT 1`, then close it. Benefit: if the pool is exhausted, this still succeeds and correctly reports DB as reachable. Drawback: a small overhead (new TCP handshake per health check). *(Recommended — correctly separates "DB is reachable" from "pool has capacity". Compose health checks typically run every 10–30s; the overhead is negligible.)*

B) **Pool connection** — acquire a session from the SQLAlchemy pool, run `SELECT 1`, release. Simpler; but if all pool connections are checked out, the probe hangs until `pool_timeout` (30 s), causing the health check to report `503` even if the DB itself is fine.

C) **Asyncpg `Connection.is_closed()` check only** — no actual query; just verify the pool has at least one non-closed connection. Fastest; does not actually confirm the DB accepts queries.

X) Other (please describe after [Answer]: tag below)

[Answer]: A

---

## SECTION 3 — Job Enqueue Failure on Upload

### Question 3
When admin uploads a recipe (`POST /api/recipes/upload`), C-05 Upload & Ingestion:
1. Writes scan files to storage
2. INSERTs the `recipes` row (PENDING)
3. Enqueues `ExtractionJob` to Redis

If step 3 fails (Redis is down, network error), what should U1 do?

A) **Fail hard — return 500 and roll back the recipe row** — The recipe row is inserted inside the same transaction as the Redis enqueue attempt; if Redis fails, the transaction rolls back, the files are left on disk (orphaned — a separate cleanup job can remove them), and the response is `503 Service Unavailable`. The admin knows the upload failed and can retry. *(Recommended — avoids a PENDING recipe row with no corresponding job, which would be stuck indefinitely. Redis is reliable with `restart=unless-stopped`.)*

B) **Soft fail — commit the recipe row, log a CRITICAL error, return 202 with a warning field** — The recipe row exists in PENDING. An admin or operator can manually trigger re-queue later. Requires a manual recovery path.

C) **Fail hard, but keep the recipe row** — return 500, keep the `recipes` row in PENDING. Allows the admin to trigger reprocessing manually via `POST /api/recipes/{id}/reprocess` once Redis recovers. No orphaned-only state, but requires `reprocess` to work from PENDING status (current state machine does not allow PENDING → re-enqueue without going through REJECTED/FAILED first; would require a new transition).

X) Other (please describe after [Answer]: tag below)

[Answer]: X) Persist files and recipe row, attempt enqueue after commit, and if enqueue fails mark the recipe as FAILED or PENDING_ENQUEUE_FAILED with an audit entry. Return 503 or 202 with warning depending on UX preference, and provide an admin retry/requeue action. add a dedicated status like ENQUEUE_FAILED, or an ingestion_error field, plus an admin retry endpoint. If you do not want a new status, use FAILED with an explicit error code in audit log. That avoids silent stuck PENDING rows while also avoiding orphaned storage objects.

---

## SECTION 4 — Structlog Context in Async Background Enqueues

### Question 4
When U1 enqueues a job to Redis (ExtractionJob, MealPlanJob, EmbeddingRefreshJob), the enqueue is an async call that runs within the same request coroutine. `structlog.contextvars` binds `request_id` and `correlation_id` per-coroutine, so they are automatically available in the enqueue call.

However, if U1 ever uses `asyncio.create_task()` for true fire-and-forget work (e.g., a non-critical post-commit side effect), the new task does NOT inherit the contextvars of the parent coroutine.

How should U1 handle structlog context propagation for any fire-and-forget tasks?

A) **Explicitly copy context before spawning** — Wrap every `asyncio.create_task()` call with `asyncio.create_task(copy_context().run(coro))` using `contextvars.copy_context()`. This copies the current structlog bindings into the new task. *(Recommended — correct; minimal boilerplate; makes all log lines from background tasks traceable.)*

B) **Pass `request_id` and `correlation_id` as explicit parameters** to any function that runs in a background task; re-bind inside. More explicit, no dependency on context propagation, but verbose.

C) **No background tasks** — U1 uses `await` for all Redis enqueues (they are fast and non-blocking enough); `asyncio.create_task()` is not used. Context propagation is not a concern. *(Also valid — if we decide U1 never spawns background tasks, this question is moot.)*

X) Other (please describe after [Answer]: tag below)

[Answer]: C since Redis enqueues run in the same request coroutine, and embedding enqueue failure is non-blocking but still can be awaited and handled as a warning. Keeping “no asyncio.create_task() in U1” is simpler and safer. If codegen later introduces fire-and-forget work, then use A as a rule for that exception.

---

## Next Steps

Once all answers are filled in, I will:
1. [x] Validate for contradictions
2. [x] Generate:
   - [x] `aidlc-docs/construction/U1-backend-api/nfr-design/nfr-design-patterns.md`
   - [x] `aidlc-docs/construction/U1-backend-api/nfr-design/logical-components.md`
3. [x] Apply cross-unit obligation X-U1-01 (update U5 healthcheck from `/health` → `/health/ready`)
