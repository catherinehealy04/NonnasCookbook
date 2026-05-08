# U2 Extraction Worker — Business Logic Model

## Architectural Invariant

**U2 never writes to Postgres directly.** All state-changing operations are delivered to U1 via authenticated HTTP calls to `/internal/recipes/*` endpoints. U2 may read from Postgres (scan metadata and recipe status only). This mirrors the same invariant enforced in U1's design (BR-ARCH-01).

---

## Extraction Pipeline Overview

The extraction worker is a long-running Python process that:
1. Blocks on the Redis `extraction` queue
2. For each job: calls U1 to mark the recipe IN_PROGRESS, reads scan metadata from Postgres, loads the scan from local storage, runs the AI pipeline (OCR → LLM extraction → classification → calibration), delivers the result to U1
3. On failure: retries with back-off, then pushes to `extraction_dlq` and marks the recipe FAILED via U1

**v1 embedding deferral**: C-16 Embedding is NOT part of the extraction pipeline. Because all v1 extractions go to `AWAITING_REVIEW`, embedding at extraction time would produce stale vectors — the admin may edit the recipe text during review before approving it. Embedding is instead triggered by U1 after approval via the `embedding_refresh` queue (see Deferred Embedding Path below).

---

## Pipeline Flow

```
Redis queue: extraction
         |
         | BRPOP (blocking pop)
         v
+---------------------+
| C-11 Job Consumer   |
| read ExtractionJob  |
+---------------------+
         |
         | POST /internal/recipes/{id}/start
         | (PENDING → IN_PROGRESS)
         v
+---------------------+
| Postgres READ       |
| - scan storage_path |
| - scan mime_type    |
| - recipe status     |  ← abort if status != IN_PROGRESS
+---------------------+
         |
         | load scan bytes from local storage
         v
+---------------------+
|    C-12 OCR         |
| adaptive preprocess |
| Tesseract extract   |
| (PDF: concat pages, |
|  cap at MAX_PDF_    |
|  PAGES, warn if cap)|
| → OcrResult         |
+---------------------+
         |
         v
+---------------------+
| C-13 Extraction LLM |
| Ollama JSON mode    |
| Pydantic validate   |
| retry up to 3x      |
| → ExtractedRecipe   |
+---------------------+
         |
         v
+---------------------+
| C-14 Classification |
| in-process model    |
| via U6 loader API   |
| filter by threshold |
| → CategoryPredictions|
+---------------------+
         |
         v
+---------------------+
| C-15 Calibrator     |
| weighted score:     |
|  OCR×0.3 +          |
|  LLM×0.5 +          |
|  class×0.2          |
| compute auto_accept |
| (not acted on, v1)  |
| → ConfidenceReport  |
+---------------------+
         |
         | POST /internal/recipes/{id}/extraction-result
         | (IN_PROGRESS → AWAITING_REVIEW, always)
         v
       done
       [C-16 Embedding not triggered here — see Deferred Embedding Path]
```

---

## Error Paths

### Pipeline failure (OCR error, LLM timeout, classification error, etc.)

```
Job fails during pipeline
         |
         | retry (exponential back-off: 5s, 30s, 120s)
         | up to MAX_JOB_RETRIES (default: 3)
         |
         +---> retry succeeds → continue pipeline
         |
         +---> retries exhausted
                    |
                    | POST /internal/recipes/{id}/failure
                    | (any → FAILED)
                    |
                    | LPUSH extraction_dlq (job payload + error_type + traceback)
                    |
                    | log CRITICAL
```

### Callback delivery failure (POST to U1 /internal/* fails with network error or 5xx)

```
Callback POST fails
         |
         | retry with exponential back-off: 5s, 30s, 120s
         | up to 3 attempts
         |
         +---> retry succeeds → done
         |
         +---> retries exhausted
                    | recipe stays IN_PROGRESS (U1 is unreachable)
                    | LPUSH extraction_dlq (job payload + computed results + error_type=CALLBACK_FAILURE)
                    | log CRITICAL (operator intervention required)
```

### Status validation abort

If after POST `/internal/recipes/{id}/start`, the subsequent Postgres status read returns a status other than `IN_PROGRESS` (e.g. recipe was concurrently cancelled or reprocessed), the worker logs a WARNING and drops the job without processing. No DLQ entry is created — this is an expected race condition.

---

## Deferred Embedding Path (C-16)

Embedding generation is triggered by U1 after admin approval, not by U2 at extraction time. The flow:

```
Admin approves recipe in U1
         |
         | U1 enqueues EmbeddingRefreshJob → Redis `embedding_refresh` queue
         v
+---------------------+
| C-11 Job Consumer   |
| read EmbeddingRefreshJob|
+---------------------+
         |
         v
+---------------------+
| C-16 Embedding      |
| format: title +     |
| ingredients +       |
| instructions        |
| POST to Ollama emb  |
| → vector[768]       |
+---------------------+
         |
         | POST /internal/recipes/{id}/embedding
         v
       done
```

This guarantees the embedding reflects the final approved recipe text, not the raw extraction draft. The same path is used when an admin edits and re-approves a recipe (U1 always enqueues `EmbeddingRefreshJob` on every approval action).

---

## Stub Mode (MODEL_MODE=stub)

When `MODEL_MODE=stub`, all AI components are replaced by deterministic fixtures. The job consumer, Postgres reads, Redis operations, and U1 callbacks all execute normally — only the AI inference steps are bypassed. This ensures the full plumbing is exercised in default CI without requiring Ollama or trained models.

**Extraction pipeline stubs:**
```
MODEL_MODE=stub
         |
         | C-12 OCR stub → realistic OcrResult (fixed text, confidence=0.95)
         | C-13 LLM stub → plausible ExtractedRecipe ("Nonna's Tomato Sauce", 3 ingredients, 2 instructions)
         | C-14 Classifier stub → one high-confidence label per dimension (Italian, Main, Vegetarian, Summer)
         | C-15 Calibrator → runs normally on stub inputs (returns deterministic ConfidenceReport)
```

**Embedding refresh pipeline stubs:**
```
MODEL_MODE=stub
         |
         | C-16 Embedding stub → unit vector (all values = 1/sqrt(768))
```

In `MODEL_MODE=strict` (production / pre-release), the U6 loader API raises `ModelNotFoundError` if artefacts are missing or hash-mismatched, causing the readiness probe to fail and the container to be marked unhealthy. Stub mode is never permitted in production.

---

## Concurrency Model

- Default: one job processed at a time (`WORKER_CONCURRENCY=1`)
- Horizontal scaling: run multiple worker container replicas (each is single-threaded by default)
- `WORKER_CONCURRENCY` env var controls within-process concurrency if set > 1
- OCR and LLM calls are CPU/GPU-bound; single-threaded default prevents resource contention

---

## Postgres Read Access

The worker reads from Postgres via a read-only DSN (`DATABASE_URL_READONLY`). It reads exactly:
- `recipe_scans` table: `storage_path`, `mime_type` (to locate and read the scan file)
- `recipes` table: `processing_status` (to validate the job is still valid before expensive processing)

No inserts, updates, or deletes. No access to other tables.

---

## Component Interaction Summary

**Extraction pipeline (triggered by `extraction` queue):**

| Component | Input | Output | External call |
|---|---|---|---|
| C-11 Job Consumer | `ExtractionJob` (Redis) | orchestrates pipeline | POST /internal/recipes/{id}/start, /extraction-result, /failure |
| C-12 OCR | scan bytes (filesystem) | `OcrResult` | Tesseract (in-process) |
| C-13 Extraction LLM | OCR text | `ExtractedRecipe` | Ollama HTTP (JSON mode) |
| C-14 Classification | recipe text | `CategoryPredictions` | U6 loader API (in-process model) |
| C-15 Calibrator | OcrResult + ExtractedRecipe + CategoryPredictions | `ConfidenceReport` | none (pure function) |

**Embedding refresh pipeline (triggered by `embedding_refresh` queue, post-approval):**

| Component | Input | Output | External call |
|---|---|---|---|
| C-11 Job Consumer | `EmbeddingRefreshJob` (Redis) | orchestrates embedding | POST /internal/recipes/{id}/embedding, /failure |
| C-16 Embedding | formatted recipe text (from approved recipe) | `vector[768]` | Ollama HTTP (embedding model) |
