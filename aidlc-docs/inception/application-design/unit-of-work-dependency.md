# Unit Dependency Matrix & Construction Order — NonnasCookbook

---

## Dependency Matrix

A row's unit **depends on** the column's unit (cannot be built/run without it).

| | U0 contracts | U1 backend | U2 extract | U3 meal-plan | U4 frontend | U5 infra | U6 ml-train |
|---|---|---|---|---|---|---|---|
| **U0 Shared Contracts** | — | | | | | | |
| **U1 Backend API** | ✓ | — | | | | ✓ | |
| **U2 Extraction Worker** | ✓ | ✓ (HTTP /internal) | — | | | ✓ | (✓) artefact contract |
| **U3 Meal Plan Worker** | ✓ | ✓ (HTTP /internal) | (✓ via embeddings) | — | | ✓ | (✓) artefact contract |
| **U4 Frontend** | | ✓ (API contract) | | | — | ✓ | |
| **U5 Infrastructure** | | | | | | — | |
| **U6 ML Training** | | | | | | (✓ for serving) | — |

**Key**:
- ✓ = hard dependency (build / runtime)
- ✓ (HTTP /internal) = worker calls U1's internal result endpoints to persist outputs; workers never write to Postgres directly
- (✓) artefact contract = U2/U3 import U6's loader API at build time; at runtime they require model artefacts in `MODEL_MODE=strict` (production) but can boot in `MODEL_MODE=stub` for local dev / default CI
- (✓ via embeddings) = U3 depends on data populated by U2 at runtime, but not at build time
- (✓ for serving) = U6 registers fine-tuned LLMs with U5's Ollama after training

---

## Dependency Reasoning

### U0 Shared Contracts — depends on nothing
The contracts package has no dependencies. It's pure data. Built first.

### U1 Backend API — depends on U0, U5
- **U0**: Imports Pydantic schemas for queue jobs and DTOs.
- **U5**: Cannot run without Postgres, Redis, and the file storage volume.

### U2 Extraction Worker — depends on U0, U1, U5, U6 (artefacts)
- **U0**: Reads `ExtractionJob` payloads from the queue using shared schemas.
- **U1**: Calls `/internal/recipes/{id}/extraction-result` to persist results. The worker never writes to Postgres directly — U1 is the sole DB writer.
- **U5**: Needs Redis (consume), Postgres (read-only paths e.g. scan metadata), Ollama (serve fine-tuned LLM and embedding model), file storage (read scans).
- **U6**: Imports the loader API at build time. At runtime requires the trained classifier and fine-tuned LLM artefacts in `MODEL_MODE=strict` (production / pre-release); may boot with placeholder outputs in `MODEL_MODE=stub` (local dev / default CI only — never production).

### U3 Meal Plan Worker — depends on U0, U1, U5, U6 (artefacts)
- Same dependencies as U2 (including the U1 HTTP dependency for `/internal/meal-plans/{id}/result`). Plus a **runtime data dependency** on U2: needs recipe embeddings populated in pgvector before it can retrieve candidates. This is a *data* dependency, not a build-time one.

### U4 Frontend — depends on U1 (API contract), U5
- **U1**: Frontend is built against the OpenAPI specification produced by the backend. API contract is the integration point.
- **U5**: Compose orchestration only (network, port mapping). The frontend's Nginx (`nginx.conf`, Dockerfile) is owned by U4, not U5.

### U5 Infrastructure — depends on nothing
Pure config and orchestration. Built first alongside U0.

### U6 ML Training — depends on U5 (for serving outputs)
- Training itself is offline and self-contained.
- The fine-tuned LLM artefacts are converted to GGUF and registered with Ollama (which lives in U5).
- The classifier artefact is placed on a volume mount that U2 reads.
- No build-time dependency on any service unit.

---

## Construction Order — Foundations First (per user choice)

The approved construction order is **foundations first**:

```
                    +------------------+
                    | U0 + U5          |  build in parallel
                    | (foundations)    |
                    +--------+---------+
                             |
                             v
                    +------------------+
                    | U1 backend-api   |  build core API
                    +--------+---------+
                             |
                             v
                    +------------------+
                    | U2 extraction-   |  build extraction pipeline
                    | worker           |  (uses placeholder models initially)
                    +--------+---------+
                             |
                             v
                    +------------------+
                    | U3 meal-plan-    |  build RAG agent
                    | worker           |
                    +--------+---------+
                             |
                             v
                    +------------------+
                    | U6 ml-training   |  train classifier, fine-tune LLM
                    +--------+---------+  (replace placeholders in U2/U3)
                             |
                             v
                    +------------------+
                    | U4 frontend      |  build UI against working API
                    +--------+---------+
                             |
                             v
                            done
```

### Numbered Order

| Step | Unit | Why this position |
|---|---|---|
| 1 | **U0 Shared Contracts** | No dependencies; everything else imports from here. |
| 2 | **U5 Infrastructure** | Database / queue / Ollama / Nginx must exist before any service can run. Can be built in parallel with U0. |
| 3 | **U1 Backend API** | Once contracts and infra are ready, the API is the next foundational layer. Frontend and operations depend on the API contract being stable. |
| 4 | **U2 Extraction Worker** | Built after U1 because the worker writes to tables U1 owns. Initially uses placeholder model artefacts. |
| 5 | **U3 Meal Plan Worker** | Built after U2 because the meal planner relies on embeddings populated by U2. |
| 6 | **U6 ML Training** | Built after the inference pipelines exist as scaffolds. Training produces the real model artefacts that replace placeholders in U2 and U3. *This is the portfolio centrepiece — gets dedicated attention once the surrounding system is provably running.* |
| 7 | **U4 Frontend** | Built last when the API is stable. Frontend testing benefits from a real backend behaving correctly. |

### Construction Order Rationale

This order has three useful properties:

1. **Each unit can be tested as it's built** — once U0 and U5 exist, every subsequent unit can be exercised against real infrastructure (Postgres + Redis) on the default CI path; heavier dependencies (Ollama, trained models) belong to a separate **full integration profile** run nightly or pre-release rather than on every PR.
2. **The hard ML work is bracketed** — `MODEL_MODE=stub` keeps U2/U3 unblocked in dev and default CI; real ML training in U6 happens when the surrounding system is proven. Stub mode is rejected by production builds (`MODEL_MODE=strict` is enforced), so placeholder AI behavior can never reach real users.
3. **Frontend benefits from a stable API** — building the Angular app against a working backend prevents API drift and rework.

---

## Inter-Unit Communication at Runtime

Unit-to-unit runtime communication follows the patterns documented in `component-dependency.md`:

| From | To | Channel |
|---|---|---|
| U4 Frontend | U1 Backend | HTTPS REST + JWT |
| U1 Backend | U5 Postgres | SQLAlchemy / asyncpg |
| U1 Backend | U5 Redis | Queue publish |
| U1 Backend | U5 File storage | Filesystem / S3 |
| U2 Worker | U5 Redis | Queue consume |
| U2 Worker | U5 Postgres | SQL **reads only** (e.g., scan metadata) |
| U2 Worker | U1 Backend | HTTP `/internal/recipes/{id}/extraction-result` (writes results) |
| U2 Worker | U5 Ollama | HTTP (extraction LLM, embedding model) |
| U2 Worker | U5 File storage | Read scans |
| U2 Worker | local model | In-process classifier loaded via U6 loader API (artefact volume) |
| U3 Worker | U5 Redis | Queue consume |
| U3 Worker | U5 Postgres + pgvector | Vector search **reads only** |
| U3 Worker | U1 Backend | HTTP `/internal/meal-plans/{id}/result` (writes plan + shopping list) |
| U3 Worker | U5 Ollama | HTTP (planning LLM, embedding model) |
| U6 Training | U5 Ollama | Model registration (offline, after training completes) |

**Inter-service communication policy**:
- U4 → U1 over the public REST API.
- U2/U3 → U1 over an internal REST API (`/internal/*`) protected by a shared-secret token, on the Compose internal network only — never exposed externally. This is the only direct service-to-service channel and exists so that U1 remains the sole writer to Postgres.
- All other coordination flows through U5's shared infrastructure (queue, read-side database access, model server, file storage). This keeps each unit independently deployable and testable.

---

## Risk Per Unit

| Unit | Risk | Mitigation |
|---|---|---|
| U0 | Low — pure data definitions | Property-based round-trip tests (PBT-02) |
| U1 | Medium — large surface area, security-critical | Per-component testing, security-baseline rules enforced at every gate |
| U2 | High — three ML components + custom calibration | Build with placeholder models first; test the *plumbing* before the *intelligence* |
| U3 | Medium-High — RAG implementation with anti-hallucination requirement | Unit-test the validator separately; PBT for "every recipe in plan exists in candidate set" |
| U4 | Medium — UI complexity, multiple personas | E2E tests for critical flows; lazy-loaded admin module reduces blast radius |
| U5 | Medium — security posture lives here | Security baseline rules audited at the infra unit gate |
| U6 | High — research-style work, hardest to predict timeline | Treat as time-boxed; ship working extraction with placeholder models if training stretches |

---

## Validation

- ✓ Every component (29) assigned to exactly one unit
- ✓ Every story (13) traceable to a primary unit (see `unit-of-work-story-map.md`)
- ✓ No circular dependencies
- ✓ Build order acyclic and consistent with dependencies
- ✓ Construction order matches user-approved choice (foundations first)
