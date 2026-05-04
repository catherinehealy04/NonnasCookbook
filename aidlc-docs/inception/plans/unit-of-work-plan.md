# Unit of Work Plan — NonnasCookbook

This stage formalises how the system breaks down into independently-buildable units. The application design already suggested 5 units (backend-api, extraction-worker, meal-plan-worker, frontend, infrastructure) plus a possible 6th for ML training. The questions below resolve a few decomposition decisions that affect the rest of construction.

Please answer each question by filling in the letter choice after the `[Answer]:` tag.

---

## SECTION 1: ML Training Pipelines

The classifier (C-14) needs training from scratch. The LLM (C-13, C-19) needs fine-tuning. Both produce model artefacts that the extraction-worker and meal-plan-worker load at runtime. The training itself is a meaningful piece of work — datasets, training scripts, evaluation, model versioning.

## Question 1
Should the ML training pipelines be their own unit?

A) **Yes — separate unit "U6: ML Training"** containing classifier training, LLM fine-tuning, dataset preparation, and evaluation scripts. Keeps training code separate from inference code; produces model artefacts consumed by U2 and U3. *(Recommended for portfolio — training pipelines are a distinct, demonstrable artefact)*
B) **No — fold training into U2 (extraction-worker)** since most training serves the extraction pipeline. Smaller surface, fewer units to coordinate.
C) **No — split training across U2 (extraction training) and U3 (meal plan fine-tuning)** so each worker owns its own training.
X) Other (please describe after [Answer]: tag below)

[Answer]: A

---

## SECTION 2: Infrastructure as a Unit

Application design described an "Infrastructure & Deployment" unit covering Docker Compose, Postgres setup, Redis, Ollama, Nginx, and migrations.

## Question 2
Should infrastructure be its own unit?

A) **Yes — separate unit "U5: Infrastructure"** for Docker Compose, env templates, Postgres + pgvector init scripts, Redis, Ollama, Nginx config, and database migrations. Makes deployment concerns first-class. *(Recommended)*
B) **No — distribute infrastructure code across the units that use it** (each service unit owns its own Dockerfile and the Compose file is a tiny shared artefact).
X) Other (please describe after [Answer]: tag below)

[Answer]: A

---

## SECTION 3: Backend Granularity

The backend-api has 10 components covering distinct domains (auth, users, recipes, search, review, favourites, meal plans, etc.). It could be one unit or split.

## Question 3
How granular should the backend be?

A) **Single unit "U1: backend-api"** containing all 10 components. They share a database, are tightly coupled by FastAPI app structure, and a single dev can build them sequentially without inter-unit coordination overhead. *(Recommended for a single-contributor project)*
B) **Two units** — "U1a: Core API" (auth, users, recipes, search, review, favourites, storage, audit) and "U1b: Meal Plan API" (meal plan endpoints + status). Splits the AI-coordinating endpoints from the standard CRUD.
C) **Per-domain units** — split into auth, recipes, search, etc. Maximum isolation, maximum coordination overhead.
X) Other (please describe after [Answer]: tag below)

[Answer]: A

---

## SECTION 4: Shared Library / Contracts

Backend and workers share data contracts (`ExtractionJob`, `MealPlanJob`, `PlanRequest`). They could duplicate the definitions or share a library.

## Question 4
How should shared cross-service contracts be handled?

A) **Shared internal library "U0: shared-contracts"** — Pydantic models for jobs, requests, and DTOs imported by all Python services. Single source of truth; refactor-safe. *(Recommended)*
B) **Duplicate the schemas in each service** — simpler, but contracts drift over time.
C) **Define contracts only in the queue payloads (JSON schemas)** — language-neutral but loses type safety.
X) Other (please describe after [Answer]: tag below)

[Answer]: A

---

## SECTION 5: Code Organisation

## Question 5
How should the source code be organised on disk?

A) **Monorepo, multi-package** — single Git repo with subdirectories per unit (`backend-api/`, `extraction-worker/`, `meal-plan-worker/`, `frontend/`, `ml-training/`, `infra/`, `shared/`). Single workflow, easy local development with Docker Compose. *(Recommended for a single contributor)*
B) **Monorepo, single package** — everything in one Python package with shared dependencies; workers and API are separate entry points.
C) **Multi-repo** — each unit gets its own Git repo. More isolation, more overhead.
X) Other (please describe after [Answer]: tag below)

[Answer]: A

---

## SECTION 6: Construction Order

## Question 6
In what order should the units move through the per-unit Construction phases (Functional Design → NFR Requirements → NFR Design → Infrastructure Design → Code Generation)?

A) **Foundations first** — U0 shared-contracts → U5 Infrastructure → U1 backend-api → U2 extraction-worker → U3 meal-plan-worker → U6 ML training → U4 frontend. Build the database/queue/Docker scaffolding first; build the frontend last when there's an API to call. *(Recommended)*
B) **AI-first** — U6 ML training → U2 extraction-worker → U3 meal-plan-worker → U0 shared-contracts → U5 infrastructure → U1 backend-api → U4 frontend. Spend early effort on the portfolio centrepiece (the ML).
C) **Vertical slice** — pick one user story (e.g. US-04 Browse) and build the slice through every unit, then iterate. More agile but harder to fit AI-DLC's per-unit structure.
X) Other (please describe after [Answer]: tag below)

[Answer]: A

---

## SECTION 7: Execution Plan (after answers received)

These steps run after questions are answered and validated:

- [x] Step 1: Analyse answers — all A, no ambiguities
- [x] Step 2: Generate `unit-of-work.md` — 7 units defined with code-organisation layout
- [x] Step 3: Generate `unit-of-work-dependency.md` — full dependency matrix + foundations-first construction order
- [x] Step 4: Generate `unit-of-work-story-map.md` — all 13 stories mapped with full component trace
- [x] Step 5: Validate every component is assigned to exactly one unit — all 29 components assigned, no orphans
- [x] Step 6: Validate every story has a clear primary unit — all 13 stories have primary + supporting units
