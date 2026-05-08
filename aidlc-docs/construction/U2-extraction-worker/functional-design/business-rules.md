# U2 Extraction Worker — Business Rules

---

## Area: ARCH — Architectural Invariant

**BR-U2-ARCH-01**: U2 must never issue INSERT, UPDATE, or DELETE statements against Postgres. All state mutations go through U1's authenticated `/internal/recipes/*` endpoints. Postgres access from U2 is read-only via a separate read-only DSN (`DATABASE_URL_READONLY`). Violation of this rule breaks the single-writer guarantee and must be treated as a blocking defect.

---

## Area: JOB — Job Consumer

**BR-U2-JOB-01**: The worker subscribes to the Redis `extraction` queue using a blocking pop (`BRPOP`). Only the `extraction` queue is consumed; the worker must not consume from `meal_plan` or any other queue.

**BR-U2-JOB-02**: Default concurrency is 1 (one job at a time). The `WORKER_CONCURRENCY` env var (integer ≥ 1) controls within-process concurrency. OCR and LLM inference are CPU/GPU-bound; single-threaded operation is the recommended default. Horizontal scaling is achieved by running multiple container replicas, each with `WORKER_CONCURRENCY=1`.

**BR-U2-JOB-03**: Before beginning expensive processing, the worker MUST call `POST /internal/recipes/{id}/start` to transition the recipe from `PENDING` to `IN_PROGRESS`. If this call fails (U1 unreachable, non-2xx), the job is treated as a pipeline failure and enters the retry/DLQ path (see BR-U2-RETRY-01).

**BR-U2-JOB-04**: After the `/start` call, the worker reads `recipes.processing_status` from Postgres. If the status is not `IN_PROGRESS`, the job is silently dropped (log WARNING, no DLQ entry). This handles the expected race where a recipe is concurrently cancelled or reset between queue enqueue and worker pickup.

**BR-U2-JOB-05**: The `ExtractionJob` payload consumed from the queue MUST include at minimum: `job_id` (UUID), `recipe_id` (UUID), `scan_ids` (list of UUIDs). Malformed payloads (Pydantic validation failure) are pushed to `extraction_dlq` immediately with `error_type=MALFORMED_PAYLOAD` and no retry.

---

## Area: RETRY — Retry and Dead-Letter Queue

**BR-U2-RETRY-01**: Any pipeline failure (OCR error, LLM timeout, classification error, embedding error, U1 `/start` failure) triggers a retry sequence: up to `MAX_JOB_RETRIES` attempts (default: 3, integer env var), with exponential back-off delays of 5 s, 30 s, and 120 s between attempts.

**BR-U2-RETRY-02**: After `MAX_JOB_RETRIES` exhausted, the worker MUST:
1. Call `POST /internal/recipes/{id}/failure` to mark the recipe `FAILED` (best-effort; if this call also fails, log CRITICAL and proceed).
2. Push the job payload plus error context (error_type, traceback, attempt_count) to `extraction_dlq` via `LPUSH`.
3. Log at CRITICAL level.

**BR-U2-RETRY-03**: Callback delivery failures (POST to `/internal/recipes/{id}/extraction-result`, `/embedding`, or `/failure`) use a separate retry sequence: up to 3 attempts with 5 s, 30 s, 120 s back-off. On exhaustion: push to `extraction_dlq` with `error_type=CALLBACK_FAILURE` (including computed pipeline results so the data is not lost), log CRITICAL. The recipe stays `IN_PROGRESS` — operator intervention is required.

**BR-U2-RETRY-04**: Retry counts are per-job and reset on each new job. There is no global retry rate limiting.

**BR-U2-RETRY-05**: `error_type` values in DLQ entries: `MALFORMED_PAYLOAD`, `OCR_FAILURE`, `LLM_FAILURE`, `CLASSIFICATION_FAILURE`, `EMBEDDING_FAILURE`, `CALLBACK_FAILURE`, `UNKNOWN`.

---

## Area: OCR — Optical Character Recognition

**BR-U2-OCR-01**: All scans MUST be preprocessed before OCR. The preprocessing pipeline is: greyscale conversion → binarisation (Otsu threshold) → deskew → despeckle → adaptive contrast enhancement (CLAHE). This pipeline is applied to every image regardless of apparent quality.

**BR-U2-OCR-02**: Supported input formats for OCR: JPEG, PNG, WebP (passed directly after preprocessing), PDF (rasterised per-page at 300 DPI before preprocessing).

**BR-U2-OCR-03 (multi-page PDF)**: For PDFs, extract text from every page independently, then concatenate in page order with a page separator marker (`\n--- PAGE {n} ---\n`). The total number of pages processed is capped at `MAX_PDF_PAGES` (default: 10, integer env var). If the PDF exceeds this cap, process only the first `MAX_PDF_PAGES` pages and log a WARNING including the recipe_id, job_id, and actual page count.

**BR-U2-OCR-04**: `OcrResult.overall_confidence` is the mean of per-page Tesseract confidence scores (0–100, normalised to 0.0–1.0). `OcrResult.page_confidences` stores the raw per-page values. `OcrResult.pages_processed` records the number of pages actually processed (may be less than total pages due to BR-U2-OCR-03 cap).

**BR-U2-OCR-05**: If Tesseract returns an empty string or confidence < 0.05 for all pages, raise `OcrFailure` immediately (do not pass empty text to the LLM). This triggers BR-U2-RETRY-01.

---

## Area: EXTRACT — LLM Extraction

**BR-U2-EXTRACT-01**: The extraction LLM is called via Ollama's HTTP API using JSON mode (`"format": "json"`). This constrains model output to valid JSON and reduces (but does not eliminate) malformed responses.

**BR-U2-EXTRACT-02**: The LLM response MUST be parsed and validated using the `ExtractedRecipe` Pydantic model. If validation fails, retry the LLM call (same prompt) up to 3 times total. If all 3 attempts fail validation, raise `LlmExtractionFailure`. This triggers BR-U2-RETRY-01.

**BR-U2-EXTRACT-03**: Required fields in `ExtractedRecipe` are: `title` (str), `ingredients` (list, min 1 item), `instructions` (list, min 1 item). All other fields (`servings`, `prep_time_minutes`, `cook_time_minutes`, `notes`, `source_attribution`, `tags`, `field_confidences`) are optional and may be `None`/empty.

**BR-U2-EXTRACT-04**: `ExtractedRecipe.field_confidences` is a dict mapping field names to float confidence scores (0.0–1.0). The LLM is prompted to self-report confidence per field. If the LLM omits `field_confidences`, default all present required fields to 0.5 and all absent optional fields to 0.0.

**BR-U2-EXTRACT-05**: The extraction prompt includes the OCR text, the `ExtractedRecipe` JSON schema, and an instruction to self-report per-field confidence. The prompt is loaded from a template file (`extraction_worker/prompts/extraction.txt`) to allow tuning without code changes.

---

## Area: CLASS — Classification

**BR-U2-CLASS-01**: The classifier is loaded in-process at startup via the U6 loader API (`ml_artefacts.load_classifier(version=CLASSIFIER_VERSION)`). It is not reloaded between jobs. Startup fails (and the container is marked unhealthy) if `MODEL_MODE=strict` and the classifier artefact is missing or hash-mismatched.

**BR-U2-CLASS-02**: Classification input is a concatenation of the recipe's title, ingredient names (without quantities), and instructions. This is the same text used for embedding (BR-U2-EMBED-02) to keep representations aligned.

**BR-U2-CLASS-03**: A label is included in `CategoryPredictions` results only if its probability exceeds `CLASSIFIER_THRESHOLD` (default: 0.5, float env var, range 0.0–1.0). All labels below the threshold are discarded.

**BR-U2-CLASS-04**: `CategoryPredictions.overall_confidence` is the mean probability of all labels that exceeded the threshold across all dimensions. If no labels exceed the threshold in any dimension, `overall_confidence = 0.0`.

**BR-U2-CLASS-05**: All predictions above the threshold are stored (passed to U1 in the extraction result). The human reviewer sees them and may correct them during the review workflow. Predictions are never withheld on grounds of low confidence — that is the reviewer's decision.

---

## Area: CALIB — Confidence Calibration

**BR-U2-CALIB-01**: `ConfidenceReport.overall_score` is a weighted combination of three component scores:
- `ocr_score` = `OcrResult.overall_confidence` (0.0–1.0)
- `llm_score` = mean of `field_confidences` values for the three required fields (`title`, first ingredient, first instruction); if any required field confidence is absent, substitute 0.5
- `class_score` = `CategoryPredictions.overall_confidence`

Formula: `overall_score = (ocr_score × 0.3) + (llm_score × 0.5) + (class_score × 0.2)`

**BR-U2-CALIB-02**: `ConfidenceReport.auto_accept = overall_score >= AUTO_ACCEPT_THRESHOLD` (default: 0.85, float env var, range 0.0–1.0). `auto_accept` is computed and included in the extraction result payload for observability and future use.

**BR-U2-CALIB-03 (v1 constraint)**: `auto_accept` is NOT acted on in the initial implementation. Regardless of `auto_accept` value, every extraction result is delivered to U1 as `AWAITING_REVIEW`. This protects recipe quality while the AI pipeline is immature. This constraint is documented and must be removed explicitly when the team decides the pipeline is production-ready.

**BR-U2-CALIB-04**: `ConfidenceReport.field_flags` is a copy of `ExtractedRecipe.field_confidences` for fields where confidence < 0.6, to surface low-confidence fields to the human reviewer. Fields at or above 0.6 are omitted from `field_flags`.

---

## Area: EMBED — Embedding Generation

**BR-U2-EMBED-01**: Embedding is generated only for recipes that are approved. In v1, because all extraction results are sent to `AWAITING_REVIEW`, embedding generation is deferred — the extraction pipeline does NOT call C-16 Embedding. The admin may edit the recipe during review, which would make an extraction-time embedding stale before approval. Embedding is instead triggered by U1 after admin approval via an `EmbeddingRefreshJob` on the `embedding_refresh` Redis queue. U2 consumes both the `extraction` and `embedding_refresh` queues.

**BR-U2-EMBED-01a**: The `embedding_refresh` consumer reads the approved recipe's final text from Postgres (title, ingredients, instructions), generates the embedding, and delivers it to U1 via `POST /internal/recipes/{id}/embedding`. This read is the only Postgres read in the embedding pipeline; it uses the same read-only DSN as the extraction pipeline.

**BR-U2-EMBED-02**: The text to embed is constructed as:
```
{title}
{ingredient_1_quantity} {ingredient_1_unit} {ingredient_1_name}
{ingredient_2_quantity} ...
...
{instruction_1}
{instruction_2}
...
```
Ingredients with null quantity/unit are included as `{name}` only. This matches the FTS text composition used in U1's `search_vector` trigger (consistent representation).

**BR-U2-EMBED-03**: The embedding model is called via Ollama HTTP API. The model name is set by `EMBEDDING_MODEL` env var. The output vector MUST be exactly 768 dimensions (`EMBEDDING_DIM=768`, matching the `recipe_embeddings` table definition from U1). If the model returns a vector of different length, raise `EmbeddingDimensionError` (treated as pipeline failure, enters retry path).

**BR-U2-EMBED-04**: The embedding is delivered to U1 via `POST /internal/recipes/{id}/embedding` with the `EmbeddingResult` payload from U0 shared contracts. Delivery failure follows BR-U2-RETRY-03.

---

## Area: STUB — Stub Mode

**BR-U2-STUB-01**: When `MODEL_MODE=stub`, each AI component returns a realistic deterministic fixture. The job consumer, Postgres reads, Redis operations, filesystem reads, and U1 callback HTTP calls all execute normally — only AI inference is bypassed.

**BR-U2-STUB-02**: Stub fixtures:
- **OCR stub**: `OcrResult(text="Nonna's Tomato Sauce\nIngredients:\n2 cans San Marzano tomatoes\n1 onion, halved\n4 tbsp butter\nMethod:\nCombine in a pot. Simmer 45 min. Remove onion.", page_confidences=[0.95], overall_confidence=0.95, pages_processed=1)`
- **LLM stub**: `ExtractedRecipe(title="Nonna's Tomato Sauce", ingredients=[...3 items...], instructions=[...2 steps...], servings=4, field_confidences={"title":0.97,"ingredients":0.91,"instructions":0.88})`
- **Classifier stub**: `CategoryPredictions(meal_types={"main":0.92}, cuisines={"italian":0.95}, dietary_labels={"vegetarian":0.88}, overall_confidence=0.917)`
- **Embedding stub** (embedding_refresh pipeline only): unit vector of length 768 (each element = `1.0 / sqrt(768)`)

**BR-U2-STUB-03**: `MODEL_MODE=stub` is rejected in production builds. The Dockerfile `CMD` or entrypoint MUST validate that `MODEL_MODE != stub` when `ENVIRONMENT=production`. If violated, the container must exit non-zero on startup.

---

## Area: READ — Postgres Read Access

**BR-U2-READ-01**: The worker reads from Postgres using a read-only DSN (`DATABASE_URL_READONLY`). This DSN is set in the environment by U5 infrastructure and connects as a read-only Postgres role.

**BR-U2-READ-02**: The worker reads exactly two tables:
- `recipe_scans`: columns `storage_path`, `mime_type` — to locate and load the scan file from local storage
- `recipes`: column `processing_status` — to validate the job is still valid before processing (BR-U2-JOB-04)

**BR-U2-READ-03**: No ORM is used for read access. The worker uses direct `asyncpg` queries (single-row selects) to minimise dependencies on U1's SQLAlchemy model definitions.

---

## PBT Properties

| ID | Property | Test type |
|---|---|---|
| PBT-U2-01 | For any valid `ExtractionJob`, the pipeline either delivers an extraction result or a failure notification to U1 — never both, never neither | Integration |
| PBT-U2-02 | `ConfidenceReport.overall_score` is always in [0.0, 1.0] for any combination of component scores | Unit |
| PBT-U2-03 | No label in `CategoryPredictions` has probability below `CLASSIFIER_THRESHOLD` | Unit |
| PBT-U2-04 | Embedding vector is always exactly `EMBEDDING_DIM=768` elements | Unit |
| PBT-U2-05 | In stub mode, every extraction job produces exactly one `/extraction-result` callback to U1 and no `/embedding` callback | Integration |
| PBT-U2-05b | In stub mode, every embedding-refresh job produces exactly one `/embedding` callback to U1 | Integration |
| PBT-U2-06 | A job that fails `MAX_JOB_RETRIES` times always produces exactly one DLQ entry and one `/failure` callback | Integration |
