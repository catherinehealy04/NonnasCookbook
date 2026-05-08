# U2 Extraction Worker — Code Generation Plan

**Unit**: U2 Extraction Worker (`extraction-worker/`)  
**Application code root**: `extraction-worker/` (workspace root — never aidlc-docs/)  
**Documentation root**: `aidlc-docs/construction/U2-extraction-worker/code/`

**Design sources**:
- `aidlc-docs/construction/U2-extraction-worker/functional-design/`
- `aidlc-docs/construction/U2-extraction-worker/nfr-requirements/`
- `aidlc-docs/construction/U2-extraction-worker/nfr-design/`
- `aidlc-docs/construction/U2-extraction-worker/infrastructure-design/`

**Stories implemented**: US-01 (AI extraction pipeline), US-03 (re-process / retry support)

---

## Unit Context

- **Consumes**: `extraction` Redis queue (ExtractionJob), `embedding_refresh` Redis queue (EmbeddingRefreshJob)
- **Calls**: U1 `/internal/recipes/{id}/start`, `/extraction-result`, `/embedding`, `/failure`
- **Reads**: Postgres (read-only DSN) — `recipe_scans` and `recipes` tables
- **Reads**: local filesystem scan files (mounted volume `/storage`)
- **Depends on**: U0 shared-contracts, U5 infrastructure (Redis, Postgres, volumes)
- **Key constraint**: U2 NEVER writes to Postgres (BR-U2-ARCH-01)

---

## Pre-generation reconciliation note

`ExtractionResult` and `ConfidenceReport` already exist in shared-contracts with a richer shape than the functional design anticipated (added during U0/U1 generation). U2 maps its internal worker types to these existing shared-contracts types. Two types are genuinely missing and must be added: `EmbeddingRefreshJob` (jobs) and `EmbeddingResult` (callbacks).

---

## Plan Steps

- [x] **Step 1** — Add `EmbeddingRefreshJob` to shared-contracts: verify existing `shared-contracts/shared_contracts/jobs/` layout and naming conventions, then create `embedding_refresh_job.py` and update `jobs/__init__.py`
- [x] **Step 2** — Add `EmbeddingResult` to shared-contracts: verify existing `shared-contracts/shared_contracts/callbacks/` layout and naming conventions, then create `embedding_result.py` and update `callbacks/__init__.py`
- [x] **Step 3** — Create `extraction-worker/` project structure and `pyproject.toml`
- [x] **Step 4** — Create `extraction-worker/extraction_worker/__init__.py` and `settings.py` (Pydantic BaseSettings, all env vars from domain-entities §7)
- [x] **Step 5** — Create `extraction-worker/extraction_worker/logging_config.py` (structlog setup + sensitive field filter — NFR-U2-OBS-01, NFR-U2-SEC-05)
- [x] **Step 6** — Create `extraction-worker/extraction_worker/metrics.py` (`extraction_dlq_total` Prometheus counter — DP-U2-METRIC-01)
- [x] **Step 7** — Create `extraction-worker/extraction_worker/circuit_breaker.py` (`OllamaCircuitBreaker` — DP-U2-CB-01)
- [x] **Step 8** — Create `extraction-worker/extraction_worker/u1_client.py` (`U1CallbackClient` — authenticated httpx wrapper for all /internal/* callbacks)
- [x] **Step 9** — Create `extraction-worker/extraction_worker/health_server.py` (`HealthServer` — asyncio.start_server, /health/live + /health/ready + /metrics — DP-U2-HEALTH-01)
- [x] **Step 10** — Create `extraction-worker/extraction_worker/consumer/inflight_lease.py` (`InFlightLeaseManager` — BLMOVE, LREM, startup recovery — DP-U2-LEASE-01)
- [x] **Step 11** — Create `extraction-worker/extraction_worker/consumer/retry_coordinator.py` (`RetryCoordinator` — back-off, DLQ push, failure callback — BR-U2-RETRY-01..05)
- [x] **Step 12** — Create `extraction-worker/extraction_worker/pipeline/calibrator.py` (`ConfidenceCalibrator` — pure function, BR-U2-CALIB-01..04, maps to shared_contracts.ConfidenceReport)
- [x] **Step 13** — Create `extraction-worker/extraction_worker/pipeline/ocr_processor.py` (`OcrProcessor` — subprocess Tesseract + OpenCV preprocessing — DP-U2-OCR-01, DP-U2-EXEC-01, BR-U2-OCR-01..05)
- [x] **Step 14** — Create `extraction-worker/extraction_worker/pipeline/extraction_client.py` (`ExtractionLLMClient` — httpx Ollama JSON mode, Pydantic validate, circuit breaker — BR-U2-EXTRACT-01..05)
- [x] **Step 15** — Create `extraction-worker/extraction_worker/pipeline/classifier_service.py` (`ClassifierService` — U6 loader API in executor, stub mode — BR-U2-CLASS-01..05)
- [x] **Step 16** — Create `extraction-worker/extraction_worker/pipeline/embedding_client.py` (`EmbeddingClient` — httpx Ollama embeddings, 768-dim check, circuit breaker — BR-U2-EMBED-01..04). **Used by the `embedding_refresh` pipeline only — not called during extraction. Embedding happens after admin approval, not at extraction time (BR-U2-EMBED-01).**
- [x] **Step 17** — Create `extraction-worker/extraction_worker/consumer/job_consumer.py` (`JobConsumerLoop` — main BLMOVE loop, dispatch, shutdown — DP-U2-SHUTDOWN-01, BR-U2-JOB-01..05)
- [x] **Step 18** — Create `extraction-worker/extraction_worker/main.py` (entry point — startup, signal handlers, startup recovery, launches health server + two consumer loops)
- [x] **Step 19** — Create `extraction-worker/extraction_worker/prompts/extraction.txt` (LLM prompt template — BR-U2-EXTRACT-05)
- [x] **Step 20** — Create unit tests: `extraction-worker/tests/unit/` (calibrator formula PBT-U2-02, circuit breaker states, retry coordinator back-off, settings validation, label threshold filtering PBT-U2-03, embedding dimension PBT-U2-04 — NFR-U2-TEST-01, NFR-U2-TEST-04)
- [x] **Step 21** — Create integration tests: `extraction-worker/tests/integration/` (testcontainers Postgres + Redis, MODEL_MODE=stub, mock U1 httpx transport — NFR-U2-TEST-02, PBT-U2-01, PBT-U2-05, PBT-U2-06, and embedding-refresh recovery tests covering PBT-U2-05b behaviour)
- [x] **Step 22** — Update CI: add U2 job to `ci/fast.yml`; add U2 job to `ci/integration.yml`
- [x] **Step 23** — Create documentation summary: `aidlc-docs/construction/U2-extraction-worker/code/code-summary.md`

---

## Step Details

### Step 1 — EmbeddingRefreshJob (shared-contracts)
- Before creating: read `shared-contracts/shared_contracts/jobs/extraction_job.py` and `jobs/__init__.py` to confirm naming conventions (base classes, field patterns, export style)
- New file: `shared-contracts/shared_contracts/jobs/embedding_refresh_job.py`
- `EmbeddingRefreshJob(CrossProcessModel, CorrelatableMixin)` with `job_id: UUID`, `recipe_id: UUID`, `schema_version: SchemaVersionStr`, `correlation_id: UUID` — same field conventions as `ExtractionJob`
- Update `shared-contracts/shared_contracts/jobs/__init__.py` to export it

### Step 2 — EmbeddingResult (shared-contracts)
- Before creating: read `shared-contracts/shared_contracts/callbacks/extraction_result.py` and `callbacks/__init__.py` to confirm naming conventions and base class usage
- New file: `shared-contracts/shared_contracts/callbacks/embedding_result.py`
- `EmbeddingResult(CrossProcessModel, CorrelatableMixin)` with `job_id: UUID`, `recipe_id: UUID`, `embedding: list[float]`, `model_version: str`, `schema_version: SchemaVersionStr`, `correlation_id: UUID`
- Validator: `len(embedding) == 768`
- Update `shared-contracts/shared_contracts/callbacks/__init__.py` to export it

### Step 3 — Project Structure + pyproject.toml
- Create `extraction-worker/` with subdirectory skeleton: `extraction_worker/`, `extraction_worker/consumer/`, `extraction_worker/pipeline/`, `extraction_worker/prompts/`, `tests/`, `tests/unit/`, `tests/integration/`
- Create `extraction-worker/pyproject.toml` per tech-stack-decisions.md: all runtime deps in `[project] dependencies`; `shared-contracts` declared as `"shared-contracts"` in `[project] dependencies` and the editable local path configured under `[tool.uv.sources]` as `shared-contracts = { path = "../shared-contracts", editable = true }` — these are separate TOML tables, not mixed together
- Create `extraction-worker/.python-version` (3.12)
- Create `extraction-worker/.gitignore`

### Steps 4–19 — Application modules
- Follow logical-components.md component map exactly
- Stub mode implemented via `settings.model_mode == "stub"` checks
- Worker-internal `OcrResult`, `CategoryPredictions`, `ComponentScores` are Python `dataclasses` (not Pydantic) — worker-local only
- `ConfidenceCalibrator` maps to `shared_contracts.value_objects.confidence.ConfidenceReport` (uses `overall_confidence`, `field_confidence`, `extraction_method`, `calibrator_version`)
- Extraction callback uses `shared_contracts.callbacks.ExtractionResult` (already exists — correct shape)

### Steps 20–21 — Tests
- Unit tests: no external services; use `unittest.mock` / `pytest.mark.asyncio`
- PBT with hypothesis: `@given(...)` strategies for float bounds, label dicts, vector lengths
- Integration tests: `testcontainers` for real Postgres + Redis; `httpx.MockTransport` for U1 callbacks

### Step 22 — CI
- Before editing: read existing `ci/fast.yml` and `ci/integration.yml` to match their exact job structure and uv version pin
- `ci/fast.yml`: add parallel job `fast-extraction-worker` with `working-directory: extraction-worker`; same uv 0.5.14 pin + `uv audit` (confirmed available — U1 CI already uses uv 0.5.14 which includes `uv audit`) + `pytest tests/unit/`
- `ci/integration.yml`: add parallel job `integration-extraction-worker` with `working-directory: extraction-worker`; `pytest tests/integration/`
