# U2 Extraction Worker — Domain Entities

---

## 1. Intermediate Data Models (Worker-Internal)

These are Python dataclasses used within the worker process. They are not persisted to Postgres directly — they are transformed into U0 contract payloads before delivery to U1.

### OcrResult

```python
@dataclass
class OcrResult:
    text: str                          # Concatenated OCR text from all pages
    page_confidences: list[float]      # Per-page Tesseract confidence (0.0–1.0)
    overall_confidence: float          # Mean of page_confidences (0.0–1.0)
    pages_processed: int               # Number of pages actually processed (may be < total due to MAX_PDF_PAGES cap)
    was_capped: bool                   # True if PDF exceeded MAX_PDF_PAGES
```

### ExtractedRecipe (worker-internal, mirrors U0 DTO)

```python
@dataclass
class ExtractedRecipe:
    title: str
    ingredients: list[Ingredient]      # See U0 shared_contracts.Ingredient
    instructions: list[str]
    servings: int | None
    prep_time_minutes: int | None
    cook_time_minutes: int | None
    notes: str | None
    source_attribution: str | None
    tags: list[str]
    field_confidences: dict[str, float]  # field_name → confidence (0.0–1.0)
```

**Note**: This mirrors `shared_contracts.ExtractedRecipe`. The worker uses the U0 model directly for LLM response parsing and delivery. The internal alias exists only for documentation clarity.

### CategoryPredictions (worker-internal, mirrors U0 DTO)

```python
@dataclass
class CategoryPredictions:
    meal_types: dict[str, float]       # label → probability (only entries > CLASSIFIER_THRESHOLD)
    cuisines: dict[str, float]
    dietary_labels: dict[str, float]
    overall_confidence: float          # Mean probability of all labels that exceeded threshold
```

**Note**: Mirrors `shared_contracts.CategoryPredictions`. The worker uses the U0 model directly.

### ConfidenceReport

```python
@dataclass
class ConfidenceReport:
    overall_score: float               # Weighted combination (see BR-U2-CALIB-01)
    auto_accept: bool                  # overall_score >= AUTO_ACCEPT_THRESHOLD (computed, not acted on in v1)
    field_flags: dict[str, float]      # Fields with confidence < 0.6: field_name → confidence
    component_scores: ComponentScores  # Breakdown for observability

@dataclass
class ComponentScores:
    ocr_score: float
    llm_score: float
    class_score: float
```

---

## 2. Job Payload (from Redis queue, defined in U0)

The worker reads `ExtractionJob` from the `extraction` Redis queue. This type is defined in U0 shared contracts.

```python
# shared_contracts.jobs.ExtractionJob (U0 — for reference)
class ExtractionJob(BaseModel):
    job_id: UUID
    recipe_id: UUID
    scan_ids: list[UUID]               # One or more scan IDs to process
    schema_version: str = "1.0"
```

---

## 3. U1 Callback Payloads (defined in U0)

These are the Pydantic models the worker POSTs to U1's internal endpoints. All are defined in U0 shared contracts.

### ExtractionResultPayload → POST /internal/recipes/{id}/extraction-result

```python
# shared_contracts.callbacks.ExtractionResultPayload (U0)
class ExtractionResultPayload(BaseModel):
    job_id: UUID
    extracted: ExtractedRecipe         # Title, ingredients, instructions, etc.
    categories: CategoryPredictions    # Labels above CLASSIFIER_THRESHOLD
    confidence: ConfidenceReportPayload

class ConfidenceReportPayload(BaseModel):
    overall_score: float
    auto_accept: bool                  # Computed but not acted on by U1 in v1 (always sends AWAITING_REVIEW)
    field_flags: dict[str, float]
    component_scores: dict[str, float] # {"ocr": x, "llm": y, "class": z}
```

### JobStartNotification → POST /internal/recipes/{id}/start

```python
# shared_contracts.callbacks.JobStartNotification (U0 — already defined in U1 design)
class JobStartNotification(BaseModel):
    job_id: UUID
    schema_version: str = "1.0"
```

### JobFailureNotification → POST /internal/recipes/{id}/failure

```python
# shared_contracts.callbacks.JobFailureNotification (U0 — already defined in U1 design)
class JobFailureNotification(BaseModel):
    job_id: UUID
    error_type: str                    # See BR-U2-RETRY-05 for valid values
    error_message: str
    schema_version: str = "1.0"
```

---

## 3b. Embedding Refresh Payloads (post-approval pipeline)

These payloads are used by the `embedding_refresh` queue consumer (C-16 path), triggered by U1 after admin approval.

### EmbeddingRefreshJob (from Redis `embedding_refresh` queue, defined in U0)

```python
# shared_contracts.jobs.EmbeddingRefreshJob (U0 — already defined in U1 design amendment)
class EmbeddingRefreshJob(BaseModel):
    job_id: UUID
    recipe_id: UUID
    schema_version: str = "1.0"
```

### EmbeddingResult → POST /internal/recipes/{id}/embedding

```python
# shared_contracts.callbacks.EmbeddingResult (U0 — already defined in U1 design amendment)
class EmbeddingResult(BaseModel):
    job_id: UUID
    embedding: list[float]             # Length must be EMBEDDING_DIM=768
    model_version: str                 # EMBEDDING_MODEL env var value
    schema_version: str = "1.0"
```

### Postgres read for embedding refresh (approved recipe text)

The embedding refresh consumer reads the approved recipe's final content from Postgres to build the embedding text. Additional columns read beyond the extraction pipeline:

| Table | Columns | Purpose |
|---|---|---|
| `recipes` | `title`, `ingredients` (JSONB), `instructions` (JSONB) | Build embedding text from approved content |

---

## 4. DLQ Entry Schema

Entries pushed to `extraction_dlq` are JSON-serialised. No U0 type is required (DLQ is operator-facing, not service-to-service).

```python
@dataclass
class DlqEntry:
    job_id: str                        # UUID as string
    recipe_id: str
    error_type: str                    # See BR-U2-RETRY-05
    error_message: str
    traceback: str
    attempt_count: int
    failed_at: str                     # ISO 8601
    # Only present for CALLBACK_FAILURE entries (preserve computed results):
    computed_extraction: dict | None
    computed_embedding: list[float] | None
```

---

## 5. Postgres Read Schema (Worker's View)

The worker reads two tables via direct `asyncpg` queries. It does not use SQLAlchemy or import U1's ORM models.

### recipe_scans (read-only)

| Column | Type | Used for |
|---|---|---|
| `scan_id` | UUID | join key from ExtractionJob.scan_ids |
| `storage_path` | TEXT | path to scan file on local filesystem |
| `mime_type` | VARCHAR(100) | determines OCR route (image vs PDF) |

### recipes (read-only)

| Column | Type | Used for |
|---|---|---|
| `recipe_id` | UUID | join key from ExtractionJob.recipe_id |
| `processing_status` | VARCHAR(20) | validate job is still valid (BR-U2-JOB-04) |

---

## 6. U0 Shared Contracts — Amendment Requirements

The following additions to U0 shared contracts are required to support U2. Items marked ✓ were already defined during U1 design; items marked NEW are first introduced by U2.

| Item | Status | Notes |
|---|---|---|
| `ExtractionJob` | ✓ U1 design | `job_id`, `recipe_id`, `scan_ids`, `schema_version` |
| `EmbeddingRefreshJob` | ✓ U1 design amendment | `job_id`, `recipe_id`; consumed from `embedding_refresh` queue |
| `JobStartNotification` | ✓ U1 design | Used for `/internal/recipes/{id}/start` |
| `JobFailureNotification` | ✓ U1 design | Used for `/internal/recipes/{id}/failure` |
| `EmbeddingResult` | ✓ U1 design amendment | Used by embedding refresh pipeline (post-approval), not extraction pipeline |
| `ExtractedRecipe` | ✓ U0 original | Worker imports directly for LLM output parsing |
| `CategoryPredictions` | ✓ U0 original | Worker imports directly for classifier output |
| `ExtractionResultPayload` | NEW | Full callback payload wrapping ExtractedRecipe + CategoryPredictions + ConfidenceReportPayload |
| `ConfidenceReportPayload` | NEW | Nested within ExtractionResultPayload |
| `DlqEntry` | NOT in U0 | Internal worker type only; not a cross-service contract |

**Action required**: Add `ExtractionResultPayload` and `ConfidenceReportPayload` to `shared_contracts/shared_contracts/callbacks.py` during U2 code generation.

---

## 7. Environment Variables

| Variable | Type | Default | Description |
|---|---|---|---|
| `MODEL_MODE` | str | `stub` | `stub` or `strict` — controls AI component behaviour |
| `WORKER_CONCURRENCY` | int | `1` | Within-process job concurrency |
| `MAX_JOB_RETRIES` | int | `3` | Max pipeline retry attempts before DLQ |
| `MAX_PDF_PAGES` | int | `10` | Page cap for multi-page PDF OCR |
| `CLASSIFIER_THRESHOLD` | float | `0.5` | Minimum probability for a label to be included |
| `AUTO_ACCEPT_THRESHOLD` | float | `0.85` | Score threshold for `auto_accept=True` (computed only in v1) |
| `EMBEDDING_MODEL` | str | (required) | Ollama embedding model name (e.g. `nomic-embed-text`) — used by embedding refresh pipeline only |
| `CLASSIFIER_VERSION` | str | (required) | U6 classifier artefact version to load |
| `DATABASE_URL_READONLY` | str | (required) | Read-only Postgres DSN |
| `REDIS_URL` | str | (required) | Redis connection URL |
| `OLLAMA_BASE_URL` | str | (required) | Ollama HTTP base URL |
| `U1_INTERNAL_BASE_URL` | str | (required) | U1 base URL for /internal/* callbacks |
| `INTERNAL_TOKEN` | str | (required) | Shared secret for U1 /internal/* authentication |
| `STORAGE_ROOT` | str | (required) | Local filesystem root where scan files are stored |
| `ENVIRONMENT` | str | `development` | `production` triggers MODEL_MODE=stub rejection |
