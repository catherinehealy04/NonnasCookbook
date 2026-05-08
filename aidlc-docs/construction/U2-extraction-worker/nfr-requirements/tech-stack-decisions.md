# U2 Extraction Worker — Tech Stack Decisions

---

## Decision Summary

| Area | Decision | Rationale |
|---|---|---|
| OCR engine | Tesseract 5 | Open-source, no API key, runs fully offline |
| Image preprocessing | Pillow + OpenCV | Pillow for format conversion; OpenCV for deskew, despeckle, CLAHE |
| PDF rasterisation | `pdf2image` (wraps `poppler`) | Standard Python PDF→image pipeline; produces PIL Images for OCR |
| LLM client | `httpx` async (same as U1) | Already a dependency via shared patterns; supports async timeouts cleanly |
| Classifier inference | PyTorch / scikit-learn via U6 loader API | In-process; no network hop; loader API abstracts framework |
| Embedding model | `nomic-embed-text` (recommended default) | 768-dim output matches `EMBEDDING_DIM=768`; fast; well-supported in Ollama |
| Queue consumer | `redis-py` async (`redis.asyncio`) | Same client used in U1; `BRPOP` for reliable blocking pop |
| Health server | `asyncio.start_server` (stdlib) | No additional framework needed for three simple endpoints; port 8092 (worker-specific, avoids U1 port conflicts) |
| Metrics | `prometheus-client` | Minimal; for `extraction_dlq_total` counter and `/metrics` endpoint |
| Structured logging | `structlog` (same as U1) | Consistency across all services |
| Dependency management | `uv` + `pyproject.toml` | Consistent with all units |
| Testing | `pytest` + `pytest-asyncio` + `hypothesis` + `testcontainers` | Consistent with U1 |

---

## Decision Detail

### Queue Consumer: redis-py async + BLMOVE in-flight lease

**Chosen**: `redis.asyncio` with `BLMOVE` (Redis 6.2+) for reliable job dequeuing into an `extraction_inflight` list. This ensures no job is silently lost on worker crash or drain-timeout shutdown.

**Pattern**:
```
BLMOVE extraction extraction_inflight LEFT RIGHT <timeout>
  → process job
  → LREM extraction_inflight 1 <job> (on success/DLQ)
  → on startup: LMOVE extraction_inflight extraction RIGHT LEFT (recovery loop)
```

**Why not BRPOP**: Plain `BRPOP` removes the job atomically — if the worker exits mid-job there is no recovery path. `BLMOVE` to an inflight list preserves the job until it is explicitly acknowledged.

---

### OCR: Tesseract 5 + Pillow + OpenCV

**Chosen**: Tesseract 5 (`pytesseract` Python binding) with Pillow for initial format handling and OpenCV for the adaptive preprocessing pipeline (greyscale → binarise → deskew → despeckle → CLAHE).

**Why not an alternative (e.g. AWS Textract, Google Vision)**: This is a portfolio project running locally. External OCR APIs introduce cost, latency, and require internet connectivity. Tesseract runs fully offline and is sufficient for the recipe scan use case.

**Why OpenCV alongside Pillow**: Pillow handles format conversion and basic ops cleanly; OpenCV's `cv2.createCLAHE()` is the standard implementation for adaptive contrast enhancement. Using both is idiomatic Python OCR practice.

**PDF rasterisation**: `pdf2image` (`pip install pdf2image`) wraps `poppler-utils` to rasterise PDF pages at 300 DPI to PIL Images, which then flow into the same preprocessing pipeline as direct image uploads.

**System dependency**: `tesseract-ocr` and `poppler-utils` must be present in the Docker image. Both are available via `apt-get` on Debian/Ubuntu base images.

---

### LLM Client: httpx (async)

**Chosen**: `httpx` with async transport and per-call timeouts (`httpx.AsyncClient(timeout=LLM_TIMEOUT_SECONDS)`).

**Why not `requests`**: asyncio-native; consistent with U1's HTTP client usage.

**Ollama API**: POST to `{OLLAMA_BASE_URL}/api/generate` with `"format": "json"` (JSON mode). Response streamed or non-streamed depending on Ollama version; use `"stream": false` for simplicity.

---

### Classifier Inference: U6 Loader API

**Chosen**: `ml_artefacts.load_classifier(version=CLASSIFIER_VERSION)` — the typed loader function produced by U6. The classifier is loaded once at startup and held in memory for the lifetime of the process.

**Framework**: Deliberately not specified here — U6 decides whether the artefact is PyTorch, scikit-learn, or ONNX. The loader API abstracts this. U2 only calls `classifier.predict(text: str) -> CategoryPredictions`.

---

### Embedding Model: nomic-embed-text (recommended default)

**Chosen**: `nomic-embed-text` as the documented default value for `EMBEDDING_MODEL`.

**Constraint**: The embedding model MUST produce exactly 768-dimensional vectors. This is enforced at runtime (BR-U2-EMBED-03). `nomic-embed-text` satisfies this constraint.

**Configurable**: `EMBEDDING_MODEL` env var allows swapping to another model, provided the operator also confirms the output dimension matches `EMBEDDING_DIM=768`. The NFR records this constraint; enforcement is a runtime check, not a build-time check.

---

### Health Server: asyncio.start_server (stdlib)

**Chosen**: Python's `asyncio.start_server` — no additional HTTP framework dependency.

**Implementation**: A coroutine running as a background `asyncio.Task` alongside the main job consumer loop. Parses the request path with basic string matching; returns JSON responses. Runs on port 8092 (worker-specific — distinct from U1's ports to avoid confusion in the Compose network). Exposes three paths:
- `GET /health/live` — always `200`
- `GET /health/ready` — checks Redis PING + model artefact status
- `GET /metrics` — Prometheus text format (delegated to `prometheus_client.generate_latest()`)

**Why not aiohttp/starlette**: Adding a framework for three endpoints creates unnecessary weight and a new dependency. The stdlib implementation is ~40 lines and covers all requirements.

---

### Metrics: prometheus-client

**Chosen**: `prometheus-client` (Python official Prometheus client).

**Usage**: One counter: `extraction_dlq_total` with labels `error_type` and `queue` (values: `extraction_dlq`, `embedding_refresh_dlq`). Exposed on the `/metrics` path of the health server.

**Why not a full metrics suite**: The only alertable metric identified in the NFR is the DLQ counter. A full metrics suite (job duration histograms, queue depth gauges) is deferred to production monitoring setup and is outside this portfolio project's scope.

---

## Full Dependency List (pyproject.toml)

Valid PEP 621 syntax. `[dependency-groups]` is the uv/PEP 735 convention for dev dependencies; `[tool.uv.sources]` declares the local editable path for shared-contracts.

```toml
[project]
name = "extraction-worker"
version = "0.1.0"
requires-python = ">=3.12"
dependencies = [
    # Shared contracts (local editable — see [tool.uv.sources])
    "shared-contracts",
    # Queue
    "redis[asyncio]>=5.0",
    # HTTP (Ollama client, U1 callbacks)
    "httpx>=0.27",
    # OCR
    "pytesseract>=0.3",
    "Pillow>=10.0",
    "opencv-python-headless>=4.9",
    "pdf2image>=1.17",
    # Schema validation
    "pydantic>=2.0",
    "pydantic-settings>=2.0",
    # Observability
    "structlog>=24.0",
    "prometheus-client>=0.20",
    # Settings
    "python-dotenv>=1.0",
]

[tool.uv.sources]
shared-contracts = { path = "../shared-contracts", editable = true }

[tool.pytest.ini_options]
asyncio_mode = "auto"

[tool.coverage.run]
source = ["extraction_worker"]

[dependency-groups]
dev = [
    "pytest>=8.0",
    "pytest-asyncio>=0.23",
    "hypothesis>=6.0",
    "testcontainers[postgres,redis]>=4.0",
    "anyio[trio]>=4.0",
    "coverage[toml]>=7.0",
]
```

**Note**: The U6 loader API package (`ml_artefacts`) is added as a local path source in `[tool.uv.sources]` when U6 is built. In `MODEL_MODE=stub` the loader is bypassed entirely, so it is not required for default CI builds.

---

## System Dependencies (Dockerfile apt-get)

```dockerfile
RUN apt-get update && apt-get install -y --no-install-recommends \
    tesseract-ocr \
    tesseract-ocr-eng \
    tesseract-ocr-ita \
    poppler-utils \
    libgl1 \
    && rm -rf /var/lib/apt/lists/*
```

`tesseract-ocr-ita`: Italian language pack for Nonna's Italian recipe text.
`libgl1`: Required by `opencv-python-headless` on Debian.
