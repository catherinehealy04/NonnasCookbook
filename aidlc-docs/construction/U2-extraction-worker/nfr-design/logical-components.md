# U2 Extraction Worker — Logical Components

---

## Component Map

```
extraction-worker/
├── extraction_worker/
│   ├── main.py                    # Entry point: event loop, startup, signal registration
│   ├── settings.py                # Pydantic Settings (all env vars)
│   ├── logging_config.py          # structlog setup + sensitive field filter
│   │
│   ├── consumer/
│   │   ├── job_consumer.py        # JobConsumerLoop — main BLMOVE loop
│   │   ├── inflight_lease.py      # InFlightLeaseManager — BLMOVE/LREM/recovery/requeue
│   │   └── retry_coordinator.py   # RetryCoordinator — back-off, DLQ push, METRIC-01
│   │
│   ├── pipeline/
│   │   ├── ocr_processor.py       # OcrProcessor — subprocess Tesseract + preprocessing
│   │   ├── extraction_client.py   # ExtractionLLMClient — httpx + circuit breaker
│   │   ├── classifier_service.py  # ClassifierService — U6 loader API in executor
│   │   ├── calibrator.py          # ConfidenceCalibrator — pure function
│   │   └── embedding_client.py    # EmbeddingClient — httpx + circuit breaker
│   │
│   ├── circuit_breaker.py         # OllamaCircuitBreaker — shared state machine
│   ├── u1_client.py               # U1CallbackClient — authenticated httpx to /internal/*
│   ├── health_server.py           # HealthServer — asyncio.start_server
│   └── metrics.py                 # MetricsRegistry — prometheus_client counters
```

---

## Component Descriptions

### `main.py` — Entry Point

**Responsibilities**:
- Create the asyncio event loop
- Initialise settings, logging, executor, Redis client, U1 client, Ollama circuit breakers
- Register SIGTERM/SIGINT handlers (DP-U2-SHUTDOWN-01)
- Validate `MODEL_MODE != stub` when `ENVIRONMENT=production` (NFR-U2-SEC-04)
- Load classifier artefact via U6 loader API (or return stub in `MODEL_MODE=stub`)
- Start health server as background task (DP-U2-HEALTH-01)
- Run startup recovery (DP-U2-LEASE-01)
- Start job consumer loops: extraction queue + embedding_refresh queue
- On shutdown: drain, requeue if needed, exit with correct code

**Depends on**: all other components

---

### `settings.py` — Configuration

Pydantic `BaseSettings` reading from environment. All env vars from `domain-entities.md` Section 7 are fields here with typed defaults. Cached singleton via `@lru_cache`.

```python
class Settings(BaseSettings):
    model_mode: Literal["stub", "strict"] = "stub"
    environment: str = "development"
    worker_concurrency: int = 1
    max_job_retries: int = 3
    max_pdf_pages: int = 10
    ocr_timeout_seconds: float = 60.0
    llm_timeout_seconds: float = 90.0
    embed_timeout_seconds: float = 30.0
    shutdown_timeout_seconds: float = 300.0
    health_port: int = 8092
    classifier_threshold: float = 0.5
    auto_accept_threshold: float = 0.85
    circuit_breaker_failure_threshold: int = 5
    circuit_breaker_cooldown_seconds: float = 60.0
    embedding_model: str
    classifier_version: str
    database_url_readonly: str
    redis_url: str
    ollama_base_url: str
    u1_internal_base_url: str
    internal_token: str
    storage_root: Path
    log_format: Literal["json", "console"] = "json"
    log_level: str = "INFO"
```

---

### `consumer/job_consumer.py` — JobConsumerLoop

**Responsibilities**:
- Run the main `while not shutdown_event.is_set()` loop
- Issue `BLMOVE` via `InFlightLeaseManager`
- Deserialise and validate job payload (`ExtractionJob` or `EmbeddingRefreshJob`)
- Dispatch to the appropriate pipeline handler
- Coordinate with `RetryCoordinator` on failure
- Log per-job timing (DP-U2-LOG-01, NFR-U2-PERF-03)
- Respect `SIGTERM` drain (DP-U2-SHUTDOWN-01)

**Two consumer instances**: one for `extraction` / `extraction_inflight`, one for `embedding_refresh` / `embedding_refresh_inflight`. Both share the same event loop and shutdown event.

---

### `consumer/inflight_lease.py` — InFlightLeaseManager

**Responsibilities**:
- Wrap `BLMOVE`, `LREM`, `LMOVE`, and startup recovery logic (DP-U2-LEASE-01)
- Manage `extraction_recovery_lock` NX acquisition and release
- Provide `async def dequeue()`, `async def acknowledge(job_json)`, `async def requeue(job_json)`, `async def recover()`

**Parameterised**: queue name, inflight list name, and lock key are constructor arguments so the same class serves both the extraction and embedding_refresh pipelines.

---

### `consumer/retry_coordinator.py` — RetryCoordinator

**Responsibilities**:
- Track attempt count per job
- Compute back-off delay (`[5, 30, 120][attempt]`)
- On exhaustion: build `DlqEntry`, push to DLQ via `LPUSH`, increment `dlq_counter` (DP-U2-METRIC-01), call U1's `/failure` endpoint
- Raise `RetryExhaustedError` to signal the consumer to acknowledge and move on

---

### `pipeline/ocr_processor.py` — OcrProcessor

**Responsibilities**:
- Preprocessing: load image/PDF, convert pages to greyscale, binarise, deskew, despeckle, CLAHE — all via `run_in_executor` (DP-U2-EXEC-01)
- PDF handling: `pdf2image.convert_from_path()` in executor; enforce `MAX_PDF_PAGES` cap; log WARNING if capped
- OCR: invoke Tesseract as subprocess per preprocessed page (DP-U2-OCR-01); enforce `OCR_TIMEOUT_SECONDS` across all pages combined
- Confidence extraction: second Tesseract subprocess call with `tsv` output to get per-word confidence; aggregate to per-page and overall scores
- Returns `OcrResult`

**Stub behaviour** (`MODEL_MODE=stub`): still loads and validates the scan file path from local storage (filesystem read is real — exercises the storage mount and path resolution). Only OpenCV preprocessing and the Tesseract subprocess are bypassed. Returns the fixed `OcrResult` from BR-U2-STUB-02 after path validation succeeds.

---

### `pipeline/extraction_client.py` — ExtractionLLMClient

**Responsibilities**:
- POST to `{OLLAMA_BASE_URL}/api/generate` with `"format": "json"` and the extraction prompt
- Enforce `LLM_TIMEOUT_SECONDS` via `httpx.AsyncClient(timeout=...)`
- Parse/validate response as `ExtractedRecipe` (Pydantic); retry up to 3× on validation failure (BR-U2-EXTRACT-02)
- Check circuit breaker before each call (DP-U2-CB-01); raise `CircuitOpenError` if open
- Record circuit breaker success/failure after each attempt
- Load prompt template from `extraction_worker/prompts/extraction.txt`
- Returns `ExtractedRecipe`

**Stub behaviour**: returns the fixed `ExtractedRecipe` from BR-U2-STUB-02.

---

### `pipeline/classifier_service.py` — ClassifierService

**Responsibilities**:
- Load classifier at startup via `ml_artefacts.load_classifier(version=settings.classifier_version)`; store as instance variable
- `warmup()`: run one inference on startup to JIT-compile/cache the model
- `classify(recipe_text: str) -> CategoryPredictions`: run inference in executor (DP-U2-EXEC-01); filter labels by `CLASSIFIER_THRESHOLD` (BR-U2-CLASS-03); compute `overall_confidence` (BR-U2-CLASS-04)
- In `MODEL_MODE=stub`: `load_classifier` is not called; `classify()` returns the fixed `CategoryPredictions` from BR-U2-STUB-02

---

### `pipeline/calibrator.py` — ConfidenceCalibrator

**Responsibilities**:
- Pure synchronous function — no executor needed (trivial arithmetic)
- Implements calibration formula from BR-U2-CALIB-01: `overall_score = ocr×0.3 + llm×0.5 + class×0.2`
- Computes `auto_accept` (BR-U2-CALIB-02); does not act on it (BR-U2-CALIB-03)
- Builds `field_flags` for fields with confidence < 0.6 (BR-U2-CALIB-04)
- Returns `ConfidenceReport`

No stub mode needed — calibrator always runs on stub inputs and produces a deterministic result.

---

### `pipeline/embedding_client.py` — EmbeddingClient

**Responsibilities**:
- POST to `{OLLAMA_BASE_URL}/api/embeddings` with the formatted recipe text (BR-U2-EMBED-02)
- Enforce `EMBED_TIMEOUT_SECONDS`
- Validate output vector length == `EMBEDDING_DIM=768` (BR-U2-EMBED-03); raise `EmbeddingDimensionError` on mismatch
- Check circuit breaker before each call (separate `OllamaCircuitBreaker` instance from extraction LLM)
- Returns `list[float]`

**Used only by the embedding_refresh pipeline** (not the extraction pipeline — DP per BR-U2-EMBED-01).

**Stub behaviour**: returns unit vector from BR-U2-STUB-02.

---

### `circuit_breaker.py` — OllamaCircuitBreaker

**Responsibilities**:
- Implements DP-U2-CB-01 state machine (`CLOSED` / `OPEN` / `HALF_OPEN`)
- Thread-safe for use from the async context (state transitions are simple assignments; Python's GIL is sufficient)
- `allow_request() -> bool`, `record_success()`, `record_failure()`
- Logs state transitions at WARNING level

Two instances created in `main.py`:
- `llm_circuit_breaker` — shared by all `ExtractionLLMClient` calls
- `embed_circuit_breaker` — shared by all `EmbeddingClient` calls

---

### `u1_client.py` — U1CallbackClient

**Responsibilities**:
- Wraps `httpx.AsyncClient` with `X-Internal-Token: {INTERNAL_TOKEN}` injected on every request
- Methods: `post_start()`, `post_extraction_result()`, `post_embedding()`, `post_failure()`
- Each method enforces its own `httpx.Timeout` (short: 10 s — U1 should be fast for callback acceptance)
- Raises `U1CallbackError` on non-2xx; caller (RetryCoordinator) handles retry (BR-U2-RETRY-03)

---

### `health_server.py` — HealthServer

**Responsibilities**:
- Implements DP-U2-HEALTH-01 using `asyncio.start_server`
- `_ready_check()`: `await redis.ping()` + `classifier_loaded` flag check + (strict mode) model hash check
- Exposes `/health/live`, `/health/ready`, `/metrics`
- Port: `settings.health_port` (default 8092)
- Runs as a background `asyncio.Task`; does not affect job consumer throughput

---

### `metrics.py` — MetricsRegistry

**Responsibilities**:
- Defines all `prometheus_client` metrics as module-level singletons
- `dlq_counter`: `Counter("extraction_dlq_total", ..., ["error_type", "queue"])`
- `generate_metrics() -> bytes`: delegates to `prometheus_client.generate_latest()`

---

## Runtime Component Interaction

```
main.py
  ├── starts: HealthServer (background task, port 8092)
  ├── runs: recover_inflight_jobs (InFlightLeaseManager.recover())
  └── starts: JobConsumerLoop × 2 (extraction, embedding_refresh)

JobConsumerLoop [extraction]
  ├── InFlightLeaseManager.dequeue() → job_json
  ├── U1CallbackClient.post_start()
  ├── asyncpg read (scan metadata + status)
  ├── OcrProcessor.process(scan_path)   [subprocess + executor]
  ├── ExtractionLLMClient.extract(ocr_text)  [httpx + circuit breaker]
  ├── ClassifierService.classify(text)  [executor]
  ├── ConfidenceCalibrator.calibrate(...)  [sync, trivial]
  ├── U1CallbackClient.post_extraction_result()
  └── InFlightLeaseManager.acknowledge()

JobConsumerLoop [embedding_refresh]
  ├── InFlightLeaseManager.dequeue() → job_json
  ├── asyncpg read (approved recipe text)
  ├── EmbeddingClient.embed(text)  [httpx + circuit breaker]
  ├── U1CallbackClient.post_embedding()
  └── InFlightLeaseManager.acknowledge()

RetryCoordinator (called on any pipeline exception)
  ├── asyncio.sleep(back_off_delay)
  ├── [on exhaustion] MetricsRegistry.dlq_counter.inc()
  ├── [on exhaustion] redis.lpush(dlq_key, dlq_entry_json)
  └── [on exhaustion] U1CallbackClient.post_failure()
```
