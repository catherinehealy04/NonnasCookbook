# U2 Extraction Worker — NFR Requirements

---

## Inherited from U1 (no re-specification needed)

The following NFR decisions carry forward from U1 and apply to U2 without change:
- Structured logging: structlog with contextvars, sensitive field masking
- Testing framework: pytest + pytest-asyncio + hypothesis + testcontainers
- Dependency management: uv + pyproject.toml
- Security baseline extension: enforced (see security rules below)
- CI split: fast (unit tests, default) / integration (testcontainers, default) / full (Ollama + trained models, profile-only)

---

## Performance

**NFR-U2-PERF-01 (Job latency soft target)**: Each extraction job SHOULD complete within 60 seconds end-to-end (from BRPOP to `/extraction-result` callback delivered). If the elapsed time exceeds 60 seconds, the worker MUST log a WARNING at job completion including `recipe_id`, `job_id`, and `elapsed_seconds`. This is a soft target — exceeding it does not fail the job.

**NFR-U2-PERF-02 (Per-component timeouts)**: Each network-bound or CPU-bound component has its own configurable timeout. A component timeout triggers an exception that enters the job retry path (BR-U2-RETRY-01):

| Env var | Default | Covers |
|---|---|---|
| `OCR_TIMEOUT_SECONDS` | 60 | Total OCR budget for a single scan — all pages combined, after `MAX_PDF_PAGES` cap is applied. This caps the whole OCR stage, not each page individually, so the total processing time for the scan remains predictable regardless of page count. |
| `LLM_TIMEOUT_SECONDS` | 90 | Ollama extraction LLM HTTP call |
| `EMBED_TIMEOUT_SECONDS` | 30 | Ollama embedding model HTTP call |

**NFR-U2-PERF-03 (Job timing log)**: Every completed job (success or failure) MUST emit a structured log entry with: `recipe_id`, `job_id`, `pipeline_stage_durations` (dict of component name → elapsed seconds), `total_elapsed_seconds`, `outcome` (success/failure/dlq).

---

## Reliability

**NFR-U2-REL-01 (Retry and DLQ)**: As specified in BR-U2-RETRY-01 through BR-U2-RETRY-05. `MAX_JOB_RETRIES` defaults to 3. Exponential back-off: 5 s, 30 s, 120 s.

**NFR-U2-REL-02 (In-flight lease and graceful shutdown)**: Plain Redis `BRPOP` removes a job from the queue atomically — if the worker crashes or times out mid-job, the job is lost. To make job recovery safe, the worker MUST use an in-flight lease pattern:

- **Dequeue**: use `BLMOVE extraction extraction_inflight LEFT RIGHT <timeout>` (atomic: pops from `extraction`, pushes to `extraction_inflight` in one operation)
- **Completion**: on successful delivery of the `/extraction-result` callback, remove the job from `extraction_inflight` with `LREM extraction_inflight 1 <serialised_job>`
- **Failure/DLQ**: on exhausted retries, remove from `extraction_inflight` before pushing to `extraction_dlq`
- **Startup recovery**: on worker startup, drain any jobs remaining in `extraction_inflight` back to the front of `extraction` (these were abandoned by a previous worker instance that crashed or timed out)

`SIGTERM` handling:
1. Stop accepting new jobs (do not issue another `BLMOVE`)
2. Allow the current job to complete (up to `SHUTDOWN_TIMEOUT_SECONDS`, default 300 s)
3. If the drain timeout is exceeded: move the in-flight job from `extraction_inflight` back to the front of `extraction` before exiting, then log WARNING and exit with code 1
4. Clean drain: exit with code 0

The same lease pattern applies to the `embedding_refresh` / `embedding_refresh_inflight` queues.

**NFR-U2-REL-03 (Embedding refresh reliability)**: The `embedding_refresh` queue consumer follows the same retry and graceful shutdown behaviour as the extraction pipeline. A failed embedding refresh is pushed to `embedding_refresh_dlq` with the same DLQ entry schema.

---

## Availability

**NFR-U2-AVAIL-01 (Health server)**: The worker runs a minimal async HTTP health server on port `HEALTH_PORT` (default: 8092) using `asyncio.start_server` (stdlib only — no additional HTTP framework). Two endpoints:
- `GET /health/live` — returns `200 {"status":"ok"}` always (process is running)
- `GET /health/ready` — returns `200 {"status":"ready"}` if Redis is reachable AND (in `MODEL_MODE=strict`) all required model artefacts are loaded; returns `503 {"status":"not_ready","reason":"..."}` otherwise

**NFR-U2-AVAIL-02 (Docker health check)**: The Compose health check targets `GET /health/ready` on `localhost:HEALTH_PORT`. Interval: 30 s, timeout: 10 s, retries: 3, start_period: 60 s (allow time for model loading in strict mode).

**NFR-U2-AVAIL-03 (Queue back-pressure)**: Worker downtime causes jobs to accumulate in the Redis `extraction` queue. No back-pressure mechanism is required at this scale — the queue is unbounded and jobs are durable until processed.

---

## Scalability

**NFR-U2-SCALE-01 (Horizontal scaling)**: Scale by running additional worker container replicas. Each replica is independent; no coordination between replicas is required (Redis BRPOP distributes jobs atomically).

**NFR-U2-SCALE-02 (Within-process concurrency)**: `WORKER_CONCURRENCY=1` is the default and recommended setting. GPU/CPU-bound OCR and LLM inference makes within-process parallelism harmful rather than helpful on a single machine. The env var exists for future environments with dedicated OCR hosts.

---

## Security

**NFR-U2-SEC-01 (Internal token for U1 callbacks)**: All HTTP calls to U1's `/internal/*` endpoints MUST include the `X-Internal-Token` header with the value of `INTERNAL_TOKEN`. This is the same shared secret used by U1 to authenticate worker callbacks (consistent with U1 NFR-U1-SEC-* design).

**NFR-U2-SEC-02 (No inbound public surface)**: The worker exposes no public network interface. The health server (port 8092) is on the Compose internal network only and MUST NOT be port-mapped to the host in production.

**NFR-U2-SEC-03 (Read-only Postgres)**: All Postgres access uses `DATABASE_URL_READONLY`, which connects as a read-only database role. The worker must not be given a write-capable DSN.

**NFR-U2-SEC-04 (MODEL_MODE stub rejection)**: When `ENVIRONMENT=production`, the worker MUST exit non-zero at startup if `MODEL_MODE=stub`. This is validated before the health server starts so the container fails its readiness probe immediately.

**NFR-U2-SEC-05 (No scan content in logs)**: OCR text and extracted recipe content MUST NOT be logged at any level. Logs may include recipe_id, job_id, confidence scores, and error messages, but never the raw text content (privacy — recipe content belongs to the user).

---

## Observability

**NFR-U2-OBS-01 (Structured logging)**: structlog with contextvars. Every log entry within a job handler MUST include `recipe_id` and `job_id` bound to the context at job start (using `structlog.contextvars.bind_contextvars`). Log format and level controlled by `LOG_FORMAT` / `LOG_LEVEL` env vars (same as U1).

**NFR-U2-OBS-02 (DLQ counter)**: A `prometheus_client` counter `extraction_dlq_total` (labels: `error_type`, `queue`) is incremented each time a job is pushed to any DLQ. The health server exposes `/metrics` (Prometheus text format) on the same port as the health endpoints.

**NFR-U2-OBS-03 (Job timing)**: Per NFR-U2-PERF-03. Pipeline stage durations are included in every job completion log entry.

---

## Maintainability / Testing

**NFR-U2-TEST-01 (Unit tests — default CI)**: pytest + hypothesis. Cover: pipeline component contracts, calibration formula, retry logic, timeout handling, graceful shutdown signal handling. No real Redis, Postgres, Ollama, or model artefacts — all external dependencies are mocked or stubbed.

**NFR-U2-TEST-02 (U2 integration tests — default CI)**: testcontainers (Postgres 17 + pgvector, Redis 7) + `MODEL_MODE=stub`. Real Redis, Postgres, and filesystem are used; U1 HTTP callbacks are mocked with `httpx.MockTransport`. These are U2-scoped integration tests — the term "end-to-end" is reserved for cross-unit tests that run U1 and U2 together against a live stack. Test flow: enqueue → `BLMOVE` → `/start` mock callback → scan read from real filesystem → stub AI pipeline → `/extraction-result` mock callback → assert `extraction_inflight` is cleared.

**NFR-U2-TEST-03 (Full integration tests — full profile only)**: Real Ollama + trained classifier artefact. `MODEL_MODE=strict`. Validates actual OCR output quality, LLM extraction JSON validity, and embedding vector dimensions. Not run on every PR.

**NFR-U2-TEST-04 (PBT coverage)**: All 7 PBT properties from `business-rules.md` must have corresponding test cases. Properties PBT-U2-01 and PBT-U2-06 are integration tests; PBT-U2-02, PBT-U2-03, PBT-U2-04 are unit tests with hypothesis.
