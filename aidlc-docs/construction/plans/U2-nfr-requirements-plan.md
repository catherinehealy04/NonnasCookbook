# U2 Extraction Worker — NFR Requirements Plan

**Unit**: U2 Extraction Worker (`extraction-worker/`)
**Design source**: `aidlc-docs/construction/U2-extraction-worker/functional-design/`

**Note**: Many NFR decisions are inherited from U1 (structlog, testcontainers, uv, security baseline, pytest + hypothesis). Questions below focus only on areas specific to an async AI worker that were not resolved by U1's NFR work.

---

## Plan Steps

- [x] **Step 1** — Answer clarifying questions (see below)
- [x] **Step 2** — Generate `nfr-requirements.md`
- [x] **Step 3** — Generate `tech-stack-decisions.md`

---

## Clarifying Questions

Please fill in each `[Answer]:` tag and reply.

---

### Q1 — Job processing latency budget

A recipe extraction involves: OCR (Tesseract, CPU-bound), one LLM call to Ollama (GPU/CPU), one classifier inference (in-process), one Ollama embedding call (post-approval path only). What is the acceptable end-to-end extraction job duration?

A) Best-effort — no hard budget; the queue just backs up if the worker is slow (fine for a personal project at low volume)
B) Soft target of 60 seconds per job — log a WARNING if exceeded but don't fail the job
C) Hard timeout of 120 seconds per job — if the total pipeline exceeds this, treat it as a failure and enter the retry path

[Answer Q1]: B

---

### Q2 — Component-level timeouts

Independent of the overall job budget, should each AI component have its own timeout?

A) Yes — separate timeouts for OCR (`OCR_TIMEOUT_SECONDS`), LLM extraction (`LLM_TIMEOUT_SECONDS`), and Ollama embedding (`EMBED_TIMEOUT_SECONDS`), all configurable via env vars
B) No — a single overall job timeout (from Q1) is sufficient; individual component hangs are handled by the job-level timeout
C) Only the LLM and embedding calls need individual timeouts (network calls to Ollama); Tesseract is in-process so no timeout needed

[Answer Q2]:A

---

### Q3 — Graceful shutdown and in-flight jobs

When the worker container is stopped (e.g. during a deploy), what should happen to the job currently being processed?

A) Let it finish — use `SIGTERM` handling with a configurable drain timeout (`SHUTDOWN_TIMEOUT_SECONDS`, default 300s); if it doesn't finish in time, abandon and let the job re-appear in the queue (Redis visibility timeout)
B) Abandon immediately on `SIGTERM` — the job will re-queue and be retried by the next worker instance; simpler but wastes any OCR/LLM work in progress
C) Checkpoint not required — at this scale, mid-job abandonment is acceptable; just ensure the job returns to the queue

[Answer Q3]:A

---

### Q4 — DLQ monitoring and alerting

When a job lands in `extraction_dlq` (after max retries exhausted), how should the operator be notified?

A) Structured log at CRITICAL level only — operator checks logs manually or via log aggregation
B) CRITICAL log + a Prometheus/metrics counter `extraction_dlq_total` that can be alerted on
C) CRITICAL log only for now — monitoring infrastructure is out of scope for this portfolio project

[Answer Q4]:B

---

### Q5 — Container resource sizing

The worker runs Tesseract OCR (CPU-heavy) and calls Ollama over HTTP. What resource constraints should the Compose limits override (`docker-compose.limits.yml`) specify?

A) Light: 2 CPUs, 2 GB RAM — sufficient if Ollama is handling the heavy LLM work externally
B) Standard: 4 CPUs, 4 GB RAM — gives headroom for adaptive OCR preprocessing on large/high-res scans
C) No hard limits in Compose — let Docker use whatever the host provides; limits are only relevant for production PaaS

[Answer Q5]:B

---

### Q6 — Readiness and liveness probes

The worker has no HTTP server. How should container health be reported to Docker Compose / a future orchestrator?

A) Filesystem sentinel file — worker writes a heartbeat file (e.g. `/tmp/worker_alive`) every N seconds; healthcheck reads it with `test -f` and checks modification time
B) Minimal HTTP health server — a tiny in-process HTTP server (e.g. one endpoint on port 8001) responds to `/health/live` and `/health/ready`; ready probe also checks Redis connectivity and (in strict mode) model artefact availability
C) No health probes — Compose `restart: unless-stopped` is sufficient for this project

[Answer Q6]:B

---

### Q7 — Embedding model choice

The embedding model is called via Ollama (`EMBEDDING_MODEL` env var). Has a specific model been decided, or should it be left configurable with a recommended default?

A) `nomic-embed-text` — open-source, 768-dim output (matches `EMBEDDING_DIM=768`), fast, well-supported in Ollama
B) `mxbai-embed-large` — higher quality, also 1024-dim; would require changing `EMBEDDING_DIM` from 768 to 1024 in U1's schema
C) Leave as configurable env var with `nomic-embed-text` as the documented default; NFR just records the constraint that output must be 768-dim

[Answer Q7]:C

---
