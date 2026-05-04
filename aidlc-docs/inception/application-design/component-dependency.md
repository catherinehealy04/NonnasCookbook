# Component Dependencies & Communication — NonnasCookbook

This document maps how components and services depend on each other and the patterns they use to communicate.

---

## High-Level Service Dependency Diagram

```mermaid
graph TB
    subgraph Client["Client"]
        BROWSER["User Browser"]
    end

    subgraph FE["frontend (Angular SPA + Nginx)"]
        ANGULAR["Angular App<br/>C-21 to C-29"]
    end

    subgraph BE["backend-api (FastAPI)"]
        API["FastAPI Components<br/>C-01 to C-10"]
    end

    subgraph EW["extraction-worker"]
        EXT["Extraction Pipeline<br/>C-11 to C-16"]
    end

    subgraph MPW["meal-plan-worker"]
        MP["Meal Planning Pipeline<br/>C-17 to C-20"]
    end

    subgraph DATA["Shared Data Layer"]
        PG[("PostgreSQL<br/>+ pgvector")]
        FS[("File Storage<br/>local FS / S3")]
        RQ[/"Redis<br/>queue + cache"/]
    end

    subgraph AI["AI Inference"]
        OLLAMA["Ollama<br/>fine-tuned LLM<br/>+ embedding model"]
    end

    BROWSER -->|HTTPS| ANGULAR
    ANGULAR -->|REST + JWT| API

    API -->|SQLAlchemy| PG
    API -->|read/write scans| FS
    API -->|enqueue jobs| RQ

    EXT -.->|consume| RQ
    EXT -->|read scans| FS
    EXT -->|HTTP| OLLAMA
    EXT -->|write results| PG

    MP -.->|consume| RQ
    MP -->|vector search<br/>+ write plans| PG
    MP -->|HTTP| OLLAMA

    style BROWSER fill:#CE93D8,stroke:#6A1B9A,color:#000
    style ANGULAR fill:#BBDEFB,stroke:#1565C0,color:#000
    style API fill:#C8E6C9,stroke:#2E7D32,color:#000
    style EXT fill:#FFE0B2,stroke:#E65100,color:#000
    style MP fill:#FFE0B2,stroke:#E65100,color:#000
    style PG fill:#F8BBD0,stroke:#880E4F,color:#000
    style FS fill:#F8BBD0,stroke:#880E4F,color:#000
    style RQ fill:#F8BBD0,stroke:#880E4F,color:#000
    style OLLAMA fill:#FFF59D,stroke:#F57F17,color:#000
```

---

## Component-to-Component Dependency Matrix

A row's component **uses** the column's component (depends on it).

### Backend API internal dependencies

| | C-01 Auth | C-02 User | C-03 Recipe | C-04 Search | C-05 Upload | C-06 Review | C-07 Fav | C-08 Plan | C-09 Storage | C-10 Audit |
|---|---|---|---|---|---|---|---|---|---|---|
| **C-01 Auth** | — |  |  |  |  |  |  |  |  | ✓ |
| **C-02 User** | ✓ | — |  |  |  |  |  |  |  | ✓ |
| **C-03 Recipe** | ✓ |  | — |  |  |  |  |  |  | ✓ |
| **C-04 Search** | ✓ |  | ✓ | — |  |  | ✓ |  |  |  |
| **C-05 Upload** | ✓ |  | ✓ |  | — |  |  |  | ✓ | ✓ |
| **C-06 Review** | ✓ |  | ✓ |  |  | — |  |  | ✓ | ✓ |
| **C-07 Favourite** | ✓ |  | ✓ |  |  |  | — |  |  |  |
| **C-08 Meal Plan** | ✓ |  | ✓ |  |  |  |  | — |  | ✓ |
| **C-09 Storage** |  |  |  |  |  |  |  |  | — |  |
| **C-10 Audit** |  |  |  |  |  |  |  |  |  | — |

### Extraction Worker internal dependencies

| | C-11 Consumer | C-12 OCR | C-13 LLM | C-14 Classifier | C-15 Calibrator | C-16 Embedding |
|---|---|---|---|---|---|---|
| **C-11 Consumer** | — | ✓ | ✓ | ✓ | ✓ | ✓ |
| **C-12 OCR** | | — | | | | |
| **C-13 LLM** | | | — | | | |
| **C-14 Classifier** | | | | — | | |
| **C-15 Calibrator** | | ✓ | ✓ | ✓ | — | |
| **C-16 Embedding** | | | | | | — |

### Meal Plan Worker internal dependencies

| | C-17 Consumer | C-18 Retriever | C-19 Plan LLM | C-20 Shopping |
|---|---|---|---|---|
| **C-17 Consumer** | — | ✓ | ✓ | ✓ |
| **C-18 Retriever** | | — | | |
| **C-19 Plan LLM** | | ✓ | — | |
| **C-20 Shopping** | | | | — |

C-18 (Retriever) reuses C-16 (Embedding Component) — embedding logic is shared between the two workers, packaged as a common library.

---

## Communication Patterns

### Pattern 1: Synchronous REST (Frontend → Backend)

| Property | Value |
|---|---|
| Direction | Frontend → backend-api |
| Transport | HTTPS, JSON bodies |
| Auth | JWT bearer token in `Authorization` header |
| Idempotency | GET/HEAD safe; POST creates; PUT idempotent |
| Error model | RFC-style `{ error, code, request_id }` payload + standard HTTP status codes |
| Backoff | Frontend retries on 5xx with exponential backoff (3 attempts) |

### Pattern 2: Async Queue (Backend → Worker)

| Property | Value |
|---|---|
| Direction | backend-api → Redis → worker |
| Transport | Redis lists / streams (RQ or arq for Python) |
| Payload | JSON-serialized job (ExtractionJob, MealPlanJob) |
| Result delivery | Worker writes results directly to PostgreSQL — backend-api reads them on status poll |
| Idempotency | Job IDs are UUIDs; workers check current DB state before mutating |
| Failure handling | Retries with exponential backoff; dead-letter queue after N attempts |

### Pattern 3: Status Polling (Frontend → Backend → DB)

For long-running operations:
- Frontend polls `GET /api/recipes/{id}` (extraction) or `GET /api/meal-plans/{id}` (meal plan)
- Backend reads the `status` column from the database
- No direct frontend-to-worker communication

Polling interval: 2 seconds, with backoff to 5 seconds after 30 seconds of polling.

### Pattern 4: Worker → Ollama (Synchronous HTTP)

| Property | Value |
|---|---|
| Direction | extraction-worker / meal-plan-worker → Ollama |
| Transport | HTTP, Ollama-native API (`POST /api/generate`, `POST /api/embeddings`) |
| Timeout | 60 seconds per LLM call; 5 seconds per embedding call |
| Retry | 2 retries on connection error; no retry on model errors (logged + surfaced) |

### Pattern 5: Worker → File Storage

| Property | Value |
|---|---|
| Direction | extraction-worker → Storage backend |
| Transport | Direct filesystem read in MVP (mounted volume in Docker Compose); HTTP/S3 later |
| Auth | Volume permissions (MVP); IAM roles (future cloud) |

---

## Data Flow Summary

### Outbound from `backend-api`
- Reads/writes PostgreSQL
- Writes/reads file storage (scans, thumbnails)
- Publishes jobs to Redis

### Outbound from `extraction-worker`
- Consumes jobs from Redis
- Reads file storage (scans only)
- HTTP to Ollama (extraction LLM + embedding model)
- Writes PostgreSQL (recipe fields, categories, embeddings, status)

### Outbound from `meal-plan-worker`
- Consumes jobs from Redis
- HTTP to Ollama (embedding model + plan generator LLM)
- Reads/writes PostgreSQL (pgvector retrieval + meal plan persistence)

### Inbound to `backend-api`
- HTTPS from frontend (only public-facing service)
- No direct internet exposure on workers, Redis, PostgreSQL, or Ollama

---

## Coupling Notes

### Tight Couplings (intentional, internal)
- C-15 Calibrator depends on the output formats of C-12, C-13, C-14 — these contracts MUST be stable across versions
- C-19 Plan Generator depends on the output of C-18 Retriever
- All backend components depend on C-09 Storage (via dependency injection of `StorageBackend`)

### Loose Couplings (intentional, between services)
- backend-api ↔ workers: only the queue message contract (`ExtractionJob`, `MealPlanJob`) — workers can be replaced or scaled without backend changes
- workers ↔ Ollama: replaceable via the Ollama HTTP contract; could swap to a custom model server later
- Storage: hidden behind `StorageBackend` interface — local filesystem swap to S3 requires zero application code changes

### Avoidable Couplings (deliberately not introduced)
- No direct database access from frontend
- No direct queue access from frontend
- Workers do not expose HTTP APIs (Pattern 2 only — async via queue)
- backend-api does not call Ollama directly in MVP (avoids coupling the API process to model startup time)
