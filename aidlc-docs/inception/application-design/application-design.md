# Application Design — NonnasCookbook (Consolidated)

This document consolidates the high-level application design for NonnasCookbook. It is the canonical reference for component identification, service layout, method signatures, and communication patterns.

For detail, see:
- `components.md` — full component definitions
- `component-methods.md` — method signatures and contracts
- `services.md` — service-level orchestration
- `component-dependency.md` — dependency matrix and communication patterns

---

## Architectural Decisions Summary

| # | Decision | Choice | Rationale |
|---|---|---|---|
| 1 | Backend architecture | **Microservices** | User preference; separates AI workloads from API layer cleanly |
| 2 | AI extraction pipeline boundary | **Separate worker container + queue** | Long-running OCR/LLM work; independent scaling; LLM RAM stays out of API process |
| 3 | Meal planning agent boundary | **Separate worker process** | Meets requirement that meal planner is independent from extraction; shared LLM infrastructure but isolated code |
| 4 | Inter-service communication | **Redis queue + REST** | Queue for async AI work; REST for client traffic; status via DB polling (no direct worker→frontend channel) |
| 5 | Frontend structure | **Single Angular SPA** | Simpler to build/maintain; admin functionality lazy-loaded |
| 6 | AI strategy | **Hybrid pipeline** — Tesseract OCR + custom-trained classifier from scratch + fine-tuned open-source LLM (Mistral/Llama via LoRA) for extraction structure + RAG-based meal planner | Strongest portfolio signal: classical ML + fine-tuning + RAG; meets "no third-party LLM API" constraint |
| 7 | Model hosting | **Ollama in Docker Compose** | Runs both fine-tuned models (GGUF format) and the embedding model; future-portable |
| 8 | File storage | **Local filesystem with `StorageBackend` interface** | Cloud-portable from day one with zero code changes |
| 9 | API style | **REST** | Standard, well-supported by FastAPI and Angular; simple to test |

---

## Service Topology

```
                                +----------------+
                                |  User Browser  |
                                +-------+--------+
                                        |
                                        | HTTPS
                                        v
                              +---------+----------+
                              |   Frontend (SPA)   |  Angular + Nginx
                              +---------+----------+
                                        |
                                        | REST + JWT
                                        v
                              +---------+----------+
                              |    backend-api     |  FastAPI
                              |    (C-01..C-10)    |
                              +-+--------+-------+-+
                                |        |       |
                       +--------+        |       +-----+
                       |                 |             |
                       v                 v             v
                +------+-------+  +------+-----+  +----+--------+
                |  PostgreSQL  |  | File Store |  |    Redis    |
                |  + pgvector  |  |  (local)   |  |   (queue)   |
                +------+-------+  +------+-----+  +-+--------+--+
                       ^                 ^          |        |
                       |                 |          |        |
                       |  results        |  scans   v        v
                       |                 |        +-+----+ +-+----+
                       |                 +--------+ ext  | | meal |
                       |                          |worker| | plan |
                       +--------------------------+ C-11 | |worker|
                                                  | -16  | | C-17 |
                                                  +--+---+ | -20  |
                                                     |     +-+----+
                                                     |       |
                                                     v       v
                                                  +--+---+---+
                                                  | Ollama   |
                                                  | (LLM +   |
                                                  | embed)   |
                                                  +----------+
```

---

## Component Inventory (29 Components)

### Backend API (10)
| ID | Component | Service | Brief |
|---|---|---|---|
| C-01 | Auth | backend-api | JWT auth, role guards, invite token validation |
| C-02 | User Management | backend-api | User CRUD, invitation lifecycle |
| C-03 | Recipe | backend-api | Recipe CRUD, Nonna flag, categories |
| C-04 | Search | backend-api | Postgres full-text search + filters |
| C-05 | Upload & Ingestion | backend-api | Scan upload, queue extraction job |
| C-06 | Review Workflow | backend-api | Pending review, side-by-side review payload |
| C-07 | Favourites | backend-api | Per-user favourite list |
| C-08 | Meal Plan | backend-api | Plan request → queue, plan retrieval |
| C-09 | Storage | backend-api | StorageBackend abstraction (local/S3) |
| C-10 | Audit & Logging | backend-api | Structured JSON logs + security events |

### Extraction Worker (6)
| ID | Component | Service | Brief |
|---|---|---|---|
| C-11 | Job Consumer | extraction-worker | Consumes extraction queue, drives pipeline |
| C-12 | OCR | extraction-worker | Tesseract + image preprocessing |
| C-13 | Extraction LLM Client | extraction-worker | Calls fine-tuned LLM via Ollama |
| C-14 | Classification | extraction-worker | Custom-trained multi-label classifier (from scratch) |
| C-15 | Confidence Calibrator | extraction-worker | Combines confidences, decides auto-accept |
| C-16 | Embedding | extraction-worker | Vector embeddings for RAG; written to pgvector |

### Meal Planning Worker (4)
| ID | Component | Service | Brief |
|---|---|---|---|
| C-17 | Plan Job Consumer | meal-plan-worker | Consumes meal_plan queue, drives RAG pipeline |
| C-18 | RAG Retriever | meal-plan-worker | pgvector similarity + hard filters |
| C-19 | Plan Generator LLM Client | meal-plan-worker | Calls fine-tuned LLM with retrieved candidates |
| C-20 | Shopping List Aggregator | meal-plan-worker | Ingredient aggregation + scaling |

### Frontend (9)
| ID | Component | Service | Brief |
|---|---|---|---|
| C-21 | Auth Module | frontend | Login, invite acceptance, route guards |
| C-22 | Browse Module | frontend | Recipe list with filters and pagination |
| C-23 | Recipe Detail Module | frontend | Full recipe view + scan viewer |
| C-24 | Search Module | frontend | Header search input + results |
| C-25 | Favourites Module | frontend | My Favourites view |
| C-26 | Admin Module (lazy) | frontend | Upload, review queue, user management |
| C-27 | Meal Planner Module | frontend | Plan request, status, results, saved plans |
| C-28 | Shared API Client | frontend | HTTP wrapper, JWT injection |
| C-29 | Shared State | frontend | Session and filter state |

---

## AI/ML Architecture (Portfolio-Critical Detail)

The AI architecture is the most distinctive part of this project and is intentionally designed to demonstrate a range of ML skills.

### Model 1: From-Scratch Multi-Label Classifier (C-14)

**Purpose**: Assign meal type, cuisine type, and dietary/allergen labels to a recipe.

**Approach**:
- **Base**: small transformer (e.g. DistilBERT) OR sentence-embedding + logistic regression — chosen during NFR Requirements based on dataset size
- **Training data**: hand-labelled subset of the recipe collection plus public recipe datasets (RecipeNLG, Food.com)
- **Outputs**: per-label probability across three category dimensions
- **Evaluation**: F1, precision/recall per label, confusion matrix
- **Inference**: in-process within the extraction worker (loaded at startup)

**Why this is portfolio-strong**: a from-scratch trained model with a real evaluation methodology demonstrates classical ML competence — distinct from pure LLM prompting.

### Model 2: Fine-Tuned Open-Source LLM (C-13, C-19)

**Purpose**: Structure raw OCR text into recipe fields (extraction) and generate meal plans (planning).

**Approach**:
- **Base**: Mistral 7B or Llama 3 8B (decided during NFR Requirements based on local hardware)
- **Fine-tuning method**: LoRA / QLoRA via PEFT — keeps fine-tuning tractable on consumer GPU
- **Training data**: synthetic + curated recipe-extraction examples and plan-generation examples; possibly two separate fine-tuned adapters sharing the same base model
- **Output format**: structured JSON parsed by the client
- **Evaluation**: extraction field-level accuracy on a held-out scan set; plan-generation human eval + hallucination rate
- **Inference**: served via Ollama in GGUF format

**Why this is portfolio-strong**: end-to-end fine-tuning with custom dataset, evaluation, and deployment.

### Model 3: Embedding Model (C-16)

**Purpose**: Vector embeddings for RAG retrieval.

**Approach**:
- Off-the-shelf open-source embedding model (e.g. `nomic-embed-text` or `mxbai-embed-large`) served by Ollama
- No training required; standard sentence-transformer practice
- 384- or 768-dimensional vectors stored in pgvector

### RAG System (C-18, C-19)

The meal planning agent is a real RAG implementation:
1. Embed plan request
2. Vector search against recipe embeddings + hard filters (dietary, cuisine)
3. Pass retrieved recipes as context to fine-tuned plan generator
4. Validate generated plan references real recipe IDs (anti-hallucination check)

This is exactly the architectural pattern hiring managers ask about for AI engineering roles in 2026.

---

## Cross-Cutting Concerns

| Concern | Where Implemented | Reference |
|---|---|---|
| Authentication | C-01 (backend) + C-21 (frontend) | SECURITY-12 |
| Authorization | FastAPI dependency guards on every protected route | SECURITY-08 |
| Input validation | Pydantic schemas at every API boundary | SECURITY-05 |
| Logging | C-10 (backend), structured stdout in workers | SECURITY-03 |
| Security headers | Nginx config + FastAPI middleware | SECURITY-04 |
| Storage encryption | Postgres encryption at rest, TLS for all connections | SECURITY-01 |
| Rate limiting | FastAPI middleware (slowapi) on auth endpoints | SECURITY-11 |
| Error handling | Global FastAPI exception handler; generic responses; full details in logs | SECURITY-09, SECURITY-15 |
| PBT — round-trip | Recipe / meal plan serialization round-trips | PBT-02 |
| PBT — invariants | Search result invariants, classifier output ranges, confidence in [0,1] | PBT-03 |
| PBT — idempotency | Favourite toggle, category assignment | PBT-04 |
| PBT — RAG anti-hallucination | Property: every recipe in a generated plan exists in the candidate set | PBT-03 |

These cross-cutting concerns will be formalised per unit during NFR Design.

---

## Open Questions Carried Forward

These are intentionally deferred to later stages where the right context exists:

| Question | Resolved In |
|---|---|
| Specific base LLM (Mistral 7B vs Llama 3 8B vs Phi 3) | NFR Requirements (per-unit, AI Extraction unit) |
| Classifier architecture (transformer fine-tune vs embedding+classifier) | NFR Requirements (per-unit, AI Extraction unit) |
| Confidence threshold for auto-accept | Functional Design (AI Extraction unit) |
| Specific OCR confidence calibration approach | Functional Design (AI Extraction unit) |
| Angular state management library (NgRx vs simple services) | NFR Design (Frontend unit) |
| Exact Postgres full-text search ranking config | Functional Design (Backend unit) |
| Specific hosting platform for future cloud migration | Infrastructure Design (Infrastructure unit) |

---

## Validation Against Requirements

| Requirement Group | Coverage |
|---|---|
| FR-01 Recipe Ingestion & AI Extraction | C-05, C-11, C-12, C-13, C-14, C-15 |
| FR-02 Recipe Data Model | C-03 (incl. Nonna flag), C-09 (scans) |
| FR-03 Multi-Category Classification | C-03, C-14 |
| FR-04 Search & Discovery | C-04, C-22, C-24 |
| FR-05 Review & Correction Workflow | C-06, C-26 |
| FR-06 Recipe Browsing & Display | C-03, C-22, C-23 |
| FR-07 User Management & Access Control | C-01, C-02, C-26 |
| FR-08 Original Scan Preservation | C-09 |
| FR-09 Favourite Recipes | C-07, C-25 |
| FR-10 AI Meal Planning Agent | C-08, C-17, C-18, C-19, C-20, C-27 |

All 10 FR groups covered.

| User Story | Components Involved |
|---|---|
| US-01 Upload + auto-extract | C-05, C-11–C-16 |
| US-02 Nonna flag | C-03, C-26 |
| US-03 Review side-by-side | C-06, C-26 |
| US-04 Browse | C-03, C-22 |
| US-05 Category filters | C-03, C-22 |
| US-06 Recipe detail | C-03, C-09, C-23 |
| US-07 Full-text search | C-04, C-24 |
| US-08 Nonna's Collection filter | C-03, C-04, C-22 |
| US-09 Favourites | C-07, C-25 |
| US-10 Dinner party plan | C-08, C-17–C-20, C-27 |
| US-11 Goal-based plan | C-08, C-17–C-20, C-27 |
| US-12 Invite family | C-02, C-26 |
| US-13 Manage users | C-02, C-26 |

All 13 user stories covered.

---

## Next Stage

After approval, the design carries forward to **Units Generation**, where the system is formally decomposed into the units of work that will move through the construction phase. The likely unit boundaries are:

- **U1**: backend-api (C-01..C-10)
- **U2**: extraction-worker (C-11..C-16) — *the heaviest ML unit*
- **U3**: meal-plan-worker (C-17..C-20) — *RAG implementation*
- **U4**: frontend (C-21..C-29)
- **U5**: infrastructure (Docker Compose, Postgres, Redis, Ollama, Nginx, migrations)

Plus a possible cross-cutting **U6** for the ML training pipelines (classifier training and LLM fine-tuning) which is its own portfolio artefact.
