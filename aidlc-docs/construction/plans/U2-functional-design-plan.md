# U2 Extraction Worker — Functional Design Plan

**Unit**: U2 Extraction Worker (`extraction-worker/`)
**Stories**: US-01 (Upload and Auto-Extract a Recipe Scan) — primary
**Components**: C-11 Job Consumer, C-12 OCR, C-13 Extraction LLM Client, C-14 Classification, C-15 Confidence Calibrator, C-16 Embedding
**Depends on**: U0 (contracts), U1 (HTTP /internal endpoints), U5 (Redis, Postgres read-path, Ollama, file storage), U6 (model artefacts + loader API)

---

## Plan Steps

- [x] **Step 1** — Answer clarifying questions (see below)
- [x] **Step 2** — Generate `business-logic-model.md` (pipeline flow, component interactions, stub mode behaviour)
- [x] **Step 3** — Generate `business-rules.md` (job consumer rules, retry/DLQ rules, OCR rules, extraction rules, classification rules, calibration rules, embedding rules, result-delivery rules)
- [x] **Step 4** — Generate `domain-entities.md` (intermediate data models: OcrResult, ExtractedRecipe, CategoryPredictions, ConfidenceReport; job payload shapes; U0 contract amendments if needed)

---

## Clarifying Questions

Please fill in each `[Answer]:` tag and reply.

---

### Q1 — Job consumer concurrency and retry strategy

The worker must consume from the Redis `extraction` queue. Two sub-questions:

**Q1a** — How many jobs should the worker process concurrently?

A) One at a time (single-threaded, simplest; safe for GPU-bound OCR + LLM)
B) A small fixed pool (e.g. 2–4 concurrent jobs, configurable via env var)
C) One at a time by default, but concurrency configurable via `WORKER_CONCURRENCY` env var

[Answer Q1a]: C, Start single-job for GPU/OCR safety, but keep WORKER_CONCURRENCY configurable. This matches the existing worker design where extraction is long-running and can scale by worker instances.

**Q1b** — What should happen when a job fails (OCR error, LLM timeout, U1 callback failure, etc.)?

A) Retry immediately up to N times, then mark the recipe FAILED via U1's `/internal/recipes/{id}/failure` and discard the job
B) Exponential back-off retries (e.g. 3 attempts: 5s, 30s, 120s), then mark FAILED and discard
C) Retry up to N times, then push to a dead-letter queue (`extraction_dlq`) for manual inspection; mark recipe FAILED via U1

[Answer Q1b]: C, Best reliability: retry, mark failed via U1, and keep a DLQ for inspection instead of silently discarding hard failures.

---

### Q2 — OCR pipeline: image preprocessing and multi-page handling

**Q2a** — Which preprocessing steps should be applied before passing an image to Tesseract?

A) Minimal: convert to greyscale + binarise only
B) Standard: greyscale + binarise + deskew + despeckle
C) Adaptive: greyscale + binarise + deskew + despeckle + adaptive contrast enhancement (good for aged/faded recipes but slower)

[Answer Q2a]: C, Your source material includes handwritten, faded, magazine cut-outs, and mixed layouts, so adaptive preprocessing is worth the extra async processing time.

**Q2b** — How should multi-page PDFs be handled?

A) Extract text from all pages and concatenate before passing to the LLM (one extraction call per upload)
B) Process each page independently and merge the structured outputs (one LLM call per page, then merge)
C) Extract text from all pages, concatenate, but cap at a maximum number of pages (e.g. 10) and log a warning if exceeded

[Answer Q2b]: C, Concatenate pages but cap them. Safer than unbounded PDFs, simpler than page-level merge logic for MVP.

---

### Q3 — LLM extraction: structured output strategy

The extraction LLM (Ollama-hosted fine-tuned model) must return a structured `ExtractedRecipe`. Two options:

A) Prompt the model to return JSON; parse with Pydantic; retry up to 3 times if the response is malformed or fails validation
B) Use Ollama's JSON mode (`"format": "json"`) to constrain output; parse with Pydantic; retry up to 3 times on validation failure
C) Use a structured output schema (Ollama grammar/JSON schema constraint); parse with Pydantic; no retry needed beyond a single attempt

[Answer Q3]: B, Use Ollama JSON mode + Pydantic + retries. I would not choose C because “no retry needed” is too optimistic for LLM output, even with schema constraints.

---

### Q4 — Classification: confidence threshold and multi-label behaviour

**Q4a** — What probability threshold should a label exceed to be included in the recipe's categories?

A) 0.5 (standard majority threshold)
B) 0.3 (permissive — include lower-confidence labels; better recall)
C) Configurable via env var `CLASSIFIER_THRESHOLD` (default 0.5)

[Answer Q4a]: C, Configurable threshold with default 0.5 gives you sane defaults plus tuning later.

**Q4b** — Should the classification result be stored even if confidence is low (leaving the final decision to the human reviewer), or should low-confidence classifications be withheld entirely?

A) Always store all predictions above the threshold; human reviewer sees them during review
B) Store predictions only when overall classification confidence exceeds a minimum bar (e.g. 0.4); otherwise store empty categories and flag for manual categorisation

[Answer Q4b]: A, Store predictions above threshold so I can review/correct them. Withholding low-confidence data is less useful for the review workflow.

---

### Q5 — Confidence calibration: auto-accept threshold

The `ConfidenceCalibrator` combines OCR confidence, LLM field confidences, and classification confidence into an `overall_score` (0.0–1.0) and an `auto_accept: bool`.

**Q5a** — What `overall_score` threshold should trigger `auto_accept = True` (recipe bypasses human review and goes directly to APPROVED)?

A) 0.90 — very conservative; almost everything goes to review
B) 0.80 — moderate; high-quality extractions auto-approved
C) Configurable via env var `AUTO_ACCEPT_THRESHOLD` (default 0.85)

[Answer Q5a]: C, Configurable AUTO_ACCEPT_THRESHOLD, default 0.85, fits the earlier requirement that confidence thresholds should be configurable.

**Q5b** — Should auto-accept actually be wired up in the initial implementation, or should it always be `False` for now (all recipes go to AWAITING_REVIEW) with the threshold logic present but gated by a feature flag?

A) Wire it up fully — high-confidence extractions go straight to APPROVED
B) Always send to AWAITING_REVIEW for now; `auto_accept` is computed and stored but not acted on (can be enabled later)

[Answer Q5b]: B, For the initial implementation, compute auto_accept but don’t act on it yet. This protects recipe quality while the OCR/LLM/classifier pipeline is immature.

---

### Q6 — Embedding generation: trigger and text content

The `EmbeddingService` (C-16) generates a vector embedding for the recipe and delivers it via U1's `/internal/recipes/{id}/embedding` endpoint.

**Q6a** — When should embedding generation be triggered?

A) Always: at the end of every extraction job, regardless of confidence or auto-accept result
B) Only when `auto_accept = True` (recipe is going straight to APPROVED); manually-reviewed recipes get embeddings triggered by U1 after the admin approves
C) Always triggered by the worker; U1 also triggers a re-embed after any admin edit (embedding is refreshed on approval)

[Answer Q6a]: A, Embed title + ingredients + instructions. Meal planning/RAG needs semantic access to the full recipe content.

**Q6b** — What text should be embedded?

A) Title + ingredients (as flat text) + instructions concatenated — full recipe content
B) Title + description + ingredient names only (no quantities) — semantic summary
C) Title only — lightweight; full-content embedding is deferred to U6

[Answer Q6b]: A, Embed title + ingredients + instructions. Meal planning/RAG needs semantic access to the full recipe content.

---

### Q7 — Stub mode: deterministic outputs

When `MODEL_MODE=stub`, each AI component must return a deterministic placeholder. What should the stub outputs look like?

A) Minimal fixed values: stub OCR returns a short fixed string; stub LLM returns a single hardcoded `ExtractedRecipe`; stub classifier returns equal-weight predictions; stub embeddings return a zero vector
B) Realistic fixed values: stub OCR returns a realistic recipe text; stub LLM returns a plausible `ExtractedRecipe` (title, 3 ingredients, 2 instructions); stub classifier returns one high-confidence label per dimension; stub embeddings return a unit vector
C) Parameterised stubs: values are configurable via env vars so different test scenarios can be exercised without code changes

[Answer Q7]: B, Realistic deterministic stubs are best for frontend/API testing. Minimal stubs are too weak; env-configurable stubs add unnecessary complexity.

---

### Q8 — Result delivery to U1: retry on callback failure

If the POST to U1's `/internal/recipes/{id}/extraction-result` (or `/internal/recipes/{id}/failure`) fails (network error, 5xx):

A) Retry up to 3 times with a short delay (5s), then log the error and drop the job (recipe stays IN_PROGRESS indefinitely — an operator will need to intervene)
B) Retry up to 3 times with exponential back-off, then push the job to the DLQ and log a critical alert; recipe stays IN_PROGRESS
C) Retry the entire job from the beginning (re-OCR, re-extract) up to 2 times before giving up

[Answer Q8]: B, Callback failure should retry with exponential backoff, then DLQ + critical log. Don’t redo OCR/LLM just because the callback failed.

---

### Q9 — Postgres read access: what does the worker read?

The worker is permitted to read from Postgres (U1 owns all writes). What does it need to read?

A) Only scan file metadata (path, MIME type) fetched by recipe ID at job start — nothing else
B) Scan file metadata + recipe status (to verify the job is still valid before expensive processing)
C) Scan file metadata + recipe status + any existing extraction draft (to support reprocessing without re-reading the file from storage)

[Answer Q9]: B, Read scan metadata + recipe status. Status check prevents wasting expensive processing on cancelled/rejected/superseded jobs.

---
