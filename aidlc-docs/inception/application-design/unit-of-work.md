# Units of Work — NonnasCookbook

**Decomposition strategy**: 7 units in a monorepo, multi-package layout. Each unit becomes either an independently-deployable container, a shared library, or a model-training package.

**Code organisation**: Single Git repository with one top-level directory per unit.

```
NonnasCookbook/
├── shared-contracts/        # U0 — Python package: Pydantic schemas (DTOs, jobs)
├── backend-api/             # U1 — FastAPI service (sole DB writer + migrations owner)
├── extraction-worker/       # U2 — Python worker container
├── meal-plan-worker/        # U3 — Python worker container
├── frontend/                # U4 — Angular SPA + Nginx (owns its own nginx.conf)
├── infra/                   # U5 — Docker Compose, init SQL, env templates
│   └── docker-compose.yml   #      single source of truth for the Compose stack
├── ml-training/             # U6 — training scripts, datasets, evaluation, model registry
├── aidlc-docs/              # AI-DLC documentation (existing)
├── Makefile                 # convenience targets (up, down, train, test, test-full)
└── README.md
```

**Ownership rules enforced by this layout**:
- `docker-compose.yml` lives only in `infra/`. The repo root has no Compose file.
- The frontend container's Nginx config (static-asset server with security headers, gzip, SPA fallback) lives only in `frontend/`. U5 has no Nginx.
- All Postgres schema migrations and writes are owned by U1. U2/U3 never `INSERT`/`UPDATE` directly — they POST results to internal U1 endpoints (see U1, U2, U3 below).

---

## Unit Definitions

### U0: Shared Contracts (`shared-contracts/`)

**Type**: Internal Python library (installed via local path or workspace).

**Purpose**: Single source of truth for cross-service data contracts.

**Contains**:
- Pydantic models for queue job payloads: `ExtractionJob`, `MealPlanJob`
- Pydantic models for cross-service DTOs: `PlanRequest`, `ExtractedRecipe`, `CategoryPredictions`, `ConfidenceReport`, `MealPlan`, `ShoppingList`
- Shared enums: `ProcessingStatus`, `CategoryDimension`, `MealPlanType`, `UserRole`, `ReviewStatus`
- Job schema versioning helpers

**Components Hosted**: None (this is data-only — no business logic). Used by U1, U2, U3.

**Deliverables**:
- `shared_contracts/` Python package
- `pyproject.toml`
- Unit tests for serialization round-trips (PBT-02)
- Versioning policy document

**Deployable Artefact**: Python wheel installed by U1, U2, U3 at build time.

---

### U1: Backend API (`backend-api/`)

**Type**: FastAPI service container.

**Purpose**: Public-facing HTTP API serving the frontend; **sole writer to the database**; owner of all schema/migrations; dispatcher of background jobs; receiver of worker results.

**Components Hosted**: C-01 Auth, C-02 User Management, C-03 Recipe, C-04 Search, C-05 Upload & Ingestion, C-06 Review Workflow, C-07 Favourites, C-08 Meal Plan, C-09 Storage, C-10 Audit & Logging.

**Deliverables**:
- FastAPI app with public REST endpoints under `/api/*`
- **Internal endpoints under `/internal/*`** for worker callbacks (e.g., `POST /internal/recipes/{id}/extraction-result`, `POST /internal/meal-plans/{id}/result`), protected by an internal-service shared-secret token
- SQLAlchemy models + Alembic migrations (this unit owns the schema; no other unit defines tables)
- JWT authentication middleware (public API) + internal-token middleware (internal API)
- Pydantic request/response schemas (importing from U0 where shared)
- Dockerfile
- Unit tests (example-based + property-based per PBT extension) — **default CI**
- Integration tests against real PostgreSQL + Redis (no mocks) — **default CI**
- Full integration tests including Ollama callbacks — **full profile only**
- OpenAPI specification auto-generated from FastAPI (covers both public and internal endpoints)

**Depends On**: U0 (contracts), U5 (Postgres, Redis, file storage).

**Deployable Artefact**: `backend-api` Docker image.

---

### U2: Extraction Worker (`extraction-worker/`)

**Type**: Background worker container.

**Purpose**: Asynchronous AI pipeline that turns scanned recipes into structured database records.

**Components Hosted**: C-11 Job Consumer, C-12 OCR, C-13 Extraction LLM Client, C-14 Classification, C-15 Confidence Calibrator, C-16 Embedding.

**Deliverables**:
- Python worker subscribing to Redis `extraction` queue
- OCR pipeline using Tesseract + image preprocessing
- LLM client integration with Ollama
- In-process classifier inference (loads trained model via U6's model-loader API; see "Model Artefact Contract" in U6)
- Confidence calibrator
- Embedding generation for newly-approved recipes
- **Result delivery**: worker POSTs final extraction results to U1's `/internal/recipes/{id}/extraction-result` endpoint. The worker does **not** write to Postgres directly. (Reads from Postgres are permitted — e.g., reading scan metadata.)
- **Stub mode**: env var `MODEL_MODE=stub` makes the worker boot with deterministic placeholder model outputs when artefacts are missing. **Stub mode is for local development and default CI only.** Production and pre-release builds set `MODEL_MODE=strict`; missing or version-mismatched artefacts MUST fail container startup (or fail the readiness probe so the container is marked unhealthy). No placeholder AI behavior is ever served to real users.
- Dockerfile
- Unit tests (incl. PBT for output structure invariants) — **default CI**
- Integration tests against real Postgres + Redis (stub model mode) — **default CI**
- Full integration tests against real Ollama + trained classifier — **full profile only**

**Depends On**: U0 (contracts), U1 (HTTP — internal result endpoints), U5 (Redis, Postgres read-path, Ollama, file storage), U6 (model artefacts + loader API).

**Deployable Artefact**: `extraction-worker` Docker image.

---

### U3: Meal Plan Worker (`meal-plan-worker/`)

**Type**: Background worker container.

**Purpose**: RAG-based meal plan generation.

**Components Hosted**: C-17 Plan Job Consumer, C-18 RAG Retriever, C-19 Plan Generator LLM Client, C-20 Shopping List Aggregator.

**Deliverables**:
- Python worker subscribing to Redis `meal_plan` queue
- pgvector retrieval with hard filters (read-only access to Postgres)
- Plan generation via fine-tuned LLM with anti-hallucination validation
- Shopping list aggregator with unit normalization and quantity scaling
- **Result delivery**: worker POSTs the generated plan + shopping list to U1's `/internal/meal-plans/{id}/result` endpoint. The worker does **not** write to Postgres directly.
- **Stub mode**: env var `MODEL_MODE=stub` makes the worker boot with deterministic placeholder plan output when the fine-tuned LLM artefact is missing. **Stub mode is for local development and default CI only.** Production and pre-release builds set `MODEL_MODE=strict`; missing or version-mismatched artefacts MUST fail container startup (or fail the readiness probe). No placeholder AI behavior is ever served to real users.
- Dockerfile
- Unit tests (PBT: every recipe in generated plan exists in candidate set) — **default CI**
- Integration tests against real Postgres + Redis (stub model mode) — **default CI**
- Full integration tests against real Ollama + fine-tuned LLM artefact — **full profile only**

**Depends On**: U0 (contracts), U1 (HTTP — internal result endpoints), U5 (Redis, Postgres+pgvector read-path, Ollama), U6 (fine-tuned LLM artefact + loader API). Runtime data dependency on U2 for populated recipe embeddings.

**Deployable Artefact**: `meal-plan-worker` Docker image.

---

### U4: Frontend (`frontend/`)

**Type**: Angular SPA served as static assets behind Nginx.

**Purpose**: Web UI for Admin (Catherine) and Viewer (Aoife) personas.

**Components Hosted**: C-21 Auth Module, C-22 Browse Module, C-23 Recipe Detail Module, C-24 Search Module, C-25 Favourites Module, C-26 Admin Module (lazy-loaded), C-27 Meal Planner Module, C-28 Shared API Client, C-29 Shared State.

**Deliverables**:
- Angular application with feature modules
- Lazy-loaded admin module
- API client wrapping HTTP + JWT interceptor
- Route guards (AuthGuard, AdminGuard)
- Unit tests (Karma + Jasmine) — **default CI**
- E2E tests (Cypress or Playwright) for critical flows — **default CI** (against U1 only, workers in stub mode); **full profile** for AI-dependent flows
- **Nginx Dockerfile and `nginx.conf` live in this unit** (static-asset server, security headers per SECURITY-04, gzip, SPA fallback). U5 does not own any Nginx config.

**Depends On**: U1 (backend API contract — OpenAPI), U5 (Compose orchestration only — port mapping; no shared Nginx config).

**Deployable Artefact**: `frontend` Docker image (Nginx + built static assets).

---

### U5: Infrastructure (`infra/`)

**Type**: Configuration and orchestration package (no application code).

**Purpose**: Provide all the infrastructure substrate the other units depend on.

**Components Hosted**: None — this unit owns infrastructure config, not components.

**Deliverables**:
- `infra/docker-compose.yml` — single source of truth for the Compose stack (no Compose file at the repo root)
- PostgreSQL container config + pgvector extension init script
- Redis container config
- Ollama container config + model-pull init script
- Migration runner service: a container that runs U1's Alembic migrations against Postgres on stack start. Compose config + entrypoint live in U5; the migration code itself is owned by U1.
- `.env.example` template; secrets convention
- Local file storage volume mounts (read-write for U1; read-only for U2/U3 where applicable)
- Internal-network configuration so U2/U3 can reach U1's `/internal/*` endpoints; the internal-token shared secret is provisioned via env vars
- Health check definitions for every container (incl. `MODEL_MODE=strict` workers reporting unhealthy when artefacts are missing)
- Backup script for Postgres data
- **Excluded from this unit**: Nginx config (owned by U4); all SQL schema and migrations (owned by U1)

**Depends On**: Nothing (this is the foundation).

**Deployable Artefact**: Docker Compose stack definition; no image of its own (uses upstream images for Postgres, Redis, Ollama).

---

### U6: ML Training (`ml-training/`)

**Type**: Training and evaluation package (offline; not deployed in production).

**Purpose**: Build the from-scratch classifier and fine-tuned LLM artefacts that U2 and U3 consume at runtime. **This is the portfolio centrepiece.**

**Components Hosted**: None directly — but produces the model artefacts consumed by C-13, C-14, C-19.

**Deliverables**:
- **Classifier training** (`ml-training/classifier/`):
  - Dataset preparation pipeline (Nonna's recipes + RecipeNLG / Food.com seed data)
  - Multi-label classifier training script (likely DistilBERT fine-tune or sentence-embedding + logistic regression — decided in NFR Requirements)
  - Evaluation: F1, precision/recall per label, confusion matrix
  - Model export to a format loadable by U2 at startup
- **LLM fine-tuning** (`ml-training/llm/`):
  - Synthetic + curated training data for recipe extraction
  - Synthetic + curated training data for meal plan generation
  - LoRA / QLoRA fine-tuning scripts via PEFT
  - Conversion to GGUF for Ollama hosting
  - Held-out evaluation set with extraction accuracy metrics
- **Embedding strategy doc** (using off-the-shelf embedding model; no training)
- **Model Artefact Contract** — the integration boundary between U6 and the runtime workers (U2, U3):
  - Registry layout: `ml-training/models/{name}/{version}/` (e.g., `models/recipe-classifier/v3/`, `models/extraction-llm/v2/`)
  - Each version directory contains a `manifest.json` with: artefact filename(s), SHA-256 hash, training-data version, evaluation metrics, framework + version, and required loader-API version
  - **Loader API**: a small Python package shipped from U6 (e.g., `ml_artefacts`) that exposes typed `load_classifier(version) -> Classifier` and `load_extraction_llm(version) -> LLMHandle` functions. U2 and U3 import this package and never read artefact files directly
  - Workers pin model versions via env vars (`CLASSIFIER_VERSION`, `EXTRACTION_LLM_VERSION`, `PLAN_LLM_VERSION`)
  - **Strict vs stub modes**: in `MODEL_MODE=strict` (production / pre-release), the loader fails if the requested version is missing or the manifest hash doesn't match. In `MODEL_MODE=stub` (local dev / default CI), the loader returns deterministic placeholder implementations and logs a prominent warning. Stub mode is never enabled in production builds
- **Reproducibility**: training run configs (YAML), random seeds logged, evaluation reports versioned
- **Documentation** writeup: dataset, methodology, results, lessons learned (this is the portfolio narrative)

**Depends On**: U5 (Ollama for serving the fine-tuned model after conversion). No runtime dependency on other units, but U2 and U3 cannot run without artefacts produced here.

**Deployable Artefact**: Trained model files (classifier `.pt`/`.pkl`/`.onnx` and LLM `.gguf`) placed in a shared volume that U2 and U3 mount at runtime. Plus a training-runner Docker image for reproducibility.

---

## Unit Summary Matrix

| Unit | Path | Type | Deployable | Components | Primary Tech |
|---|---|---|---|---|---|
| U0 | `shared-contracts/` | Library | No (installed by others) | — | Python, Pydantic |
| U1 | `backend-api/` | Service | Docker image | C-01..C-10 | Python, FastAPI, SQLAlchemy |
| U2 | `extraction-worker/` | Worker | Docker image | C-11..C-16 | Python, Tesseract, PyTorch/Hugging Face, Ollama client |
| U3 | `meal-plan-worker/` | Worker | Docker image | C-17..C-20 | Python, pgvector client, Ollama client |
| U4 | `frontend/` | SPA | Docker image (Nginx) | C-21..C-29 | TypeScript, Angular, RxJS |
| U5 | `infra/` | Infra config | Compose stack | — | Docker Compose, Postgres, Redis, Ollama, Nginx |
| U6 | `ml-training/` | Training pkg | Model artefacts | — | Python, PyTorch, Hugging Face, PEFT, Tesseract for label collection |

**Total**: 7 units, 29 components fully assigned, 13 user stories fully covered.

---

## Component-to-Unit Assignment (Validation)

Every component from the application design is assigned to exactly one unit:

| Component | Unit |
|---|---|
| C-01 Auth | U1 |
| C-02 User Management | U1 |
| C-03 Recipe | U1 |
| C-04 Search | U1 |
| C-05 Upload & Ingestion | U1 |
| C-06 Review Workflow | U1 |
| C-07 Favourites | U1 |
| C-08 Meal Plan | U1 |
| C-09 Storage | U1 |
| C-10 Audit & Logging | U1 |
| C-11 Job Consumer | U2 |
| C-12 OCR | U2 |
| C-13 Extraction LLM Client | U2 |
| C-14 Classification | U2 |
| C-15 Confidence Calibrator | U2 |
| C-16 Embedding | U2 |
| C-17 Plan Job Consumer | U3 |
| C-18 RAG Retriever | U3 |
| C-19 Plan Generator LLM Client | U3 |
| C-20 Shopping List Aggregator | U3 |
| C-21 Auth Module | U4 |
| C-22 Browse Module | U4 |
| C-23 Recipe Detail Module | U4 |
| C-24 Search Module | U4 |
| C-25 Favourites Module | U4 |
| C-26 Admin Module | U4 |
| C-27 Meal Planner Module | U4 |
| C-28 Shared API Client | U4 |
| C-29 Shared State | U4 |

All 29 components assigned. No orphans. No duplicates.
