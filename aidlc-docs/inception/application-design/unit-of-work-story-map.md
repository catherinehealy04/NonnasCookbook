# Story → Unit Mapping — NonnasCookbook

Each user story is mapped to the primary unit that implements its core value, plus any supporting units that contribute. "Primary" means the unit that owns the story's main acceptance criteria.

---

## Master Mapping

| Story | Title | Primary Unit | Supporting Units |
|---|---|---|---|
| US-01 | Upload and Auto-Extract a Recipe Scan | **U2 extraction-worker** | U1 (upload endpoint, recipe persistence), U5 (storage, queue, Ollama), U6 (model artefacts) |
| US-02 | Flag a Recipe as Part of Nonna's Original Collection | **U1 backend-api** | U4 (toggle UI in upload + edit forms) |
| US-03 | Review and Correct a Low-Confidence AI Extraction | **U1 backend-api** | U4 (side-by-side review UI in admin module), U2 (re-process action republishes to queue) |
| US-04 | Browse the Full Recipe Collection | **U4 frontend** | U1 (recipe list endpoint with pagination), U5 (storage for thumbnails) |
| US-05 | Filter Recipes by Category | **U1 backend-api** | U4 (filter UI), U2 (categories populated by classifier) |
| US-06 | View a Recipe in Full Detail | **U4 frontend** | U1 (recipe detail endpoint), U5 (scan retrieval) |
| US-07 | Search Across the Entire Recipe Collection | **U1 backend-api** | U4 (search input + results UI), U5 (Postgres FTS) |
| US-08 | Browse Only Nonna's Original Recipes | **U1 backend-api** | U4 (Nonna toggle UI) |
| US-09 | Favourite and Manage Personal Favourite Recipes | **U1 backend-api** | U4 (heart icon, my-favourites view) |
| US-10 | Plan a Dinner Party Menu from the Collection | **U3 meal-plan-worker** | U1 (request endpoint, plan persistence), U4 (planner UI), U5 (pgvector, Ollama), U6 (fine-tuned LLM) |
| US-11 | Generate a Goal-Based Meal Plan | **U3 meal-plan-worker** | U1 (request endpoint, plan persistence), U4 (planner UI), U5 (pgvector, Ollama), U6 (fine-tuned LLM) |
| US-12 | Invite a Family Member to Access the Collection | **U1 backend-api** | U4 (invite UI, registration via token), U5 (email-sending integration) |
| US-13 | Manage User Access | **U1 backend-api** | U4 (user management UI in admin module) |

---

## Unit Story Load

How many stories does each unit primarily own?

| Unit | Primary Stories | Story IDs |
|---|---|---|
| U0 Shared Contracts | 0 | — *(infrastructure for others)* |
| U1 Backend API | 7 | US-02, US-03, US-05, US-07, US-08, US-09, US-12, US-13 |
| U2 Extraction Worker | 1 | US-01 |
| U3 Meal Plan Worker | 2 | US-10, US-11 |
| U4 Frontend | 3 | US-04, US-06 + every story has a UI |
| U5 Infrastructure | 0 | — *(supports every story)* |
| U6 ML Training | 0 | — *(produces artefacts that enable US-01, US-10, US-11)* |

Wait — recount: U1 primary = US-02, US-03, US-05, US-07, US-08, US-09, US-12, US-13 = 8 stories.

| Unit | Primary Stories | Count |
|---|---|---|
| U0 Shared Contracts | — | 0 |
| U1 Backend API | US-02, US-03, US-05, US-07, US-08, US-09, US-12, US-13 | 8 |
| U2 Extraction Worker | US-01 | 1 |
| U3 Meal Plan Worker | US-10, US-11 | 2 |
| U4 Frontend | US-04, US-06 | 2 |
| U5 Infrastructure | — | 0 |
| U6 ML Training | — | 0 |
| **Total** | | **13** |

All 13 stories assigned to a primary unit. ✓

Even though U0, U5, and U6 don't own any story as primary, they support nearly all of them — a story cannot ship without the infrastructure substrate, contracts, and (for AI stories) the trained models.

---

## Story-to-Component Trace (Detailed)

For each story, the components in each contributing unit:

### US-01 — Upload and Auto-Extract
- U1: C-05 Upload, C-09 Storage, C-03 Recipe (initial draft)
- U2: C-11 Job Consumer, C-12 OCR, C-13 Extraction LLM, C-14 Classifier, C-15 Calibrator, C-16 Embedding
- U5: Postgres, Redis, Ollama, file storage
- U6: trained classifier model + fine-tuned LLM
- U4: upload form in admin module (C-26)

### US-02 — Nonna's Collection Flag
- U1: C-03 Recipe (flag column)
- U4: C-26 Admin Module (upload form + edit form), C-23 Recipe Detail (badge)

### US-03 — Side-by-Side Review
- U1: C-06 Review Workflow, C-09 Storage (scan retrieval)
- U2: C-11 (re-process flow if rejected and re-submitted)
- U4: C-26 Admin Module (review queue + review detail)

### US-04 — Browse
- U1: C-03 Recipe (list query)
- U4: C-22 Browse Module, C-29 Shared State
- U5: file storage (thumbnails)

### US-05 — Category Filters
- U1: C-03 Recipe (filter query), C-04 Search (composes filters)
- U4: C-22 Browse Module (filter UI), C-29 Shared State (active filters)

### US-06 — Recipe Detail
- U1: C-03 Recipe (get-by-ID), C-09 Storage (scan URL)
- U4: C-23 Recipe Detail Module

### US-07 — Full-Text Search
- U1: C-04 Search
- U4: C-24 Search Module
- U5: Postgres tsvector index

### US-08 — Nonna's Collection Filter
- U1: C-03 Recipe (filter), C-04 Search (composes filter)
- U4: C-22 Browse Module (toggle)

### US-09 — Favourites
- U1: C-07 Favourites
- U4: C-23 Recipe Detail (heart icon), C-25 Favourites Module

### US-10 — Dinner Party Plan
- U1: C-08 Meal Plan (request, status, persist)
- U3: C-17 Plan Job Consumer, C-18 RAG Retriever, C-19 Plan Generator, C-20 Shopping List
- U5: Redis, pgvector, Ollama
- U6: fine-tuned plan-generation LLM
- U4: C-27 Meal Planner Module

### US-11 — Goal-Based Plan
- Same components as US-10 (the difference is in the plan request shape, not the implementation)

### US-12 — Invite Family
- U1: C-02 User Management (Invitation), C-01 Auth (token validation), C-10 Audit
- U4: C-26 Admin Module (invitation UI), C-21 Auth Module (registration via token)
- U5: email integration (SMTP via env config)

### US-13 — Manage Users
- U1: C-02 User Management, C-01 Auth, C-10 Audit
- U4: C-26 Admin Module (user list + deactivate UI)

---

## Coverage Validation

- **Stories covered**: 13/13 ✓
- **Components used**: every component appears in at least one story trace ✓
- **Units involved**: every service unit (U1–U4) participates in multiple stories ✓
- **Foundation units (U0, U5, U6)**: support every applicable story implicitly ✓

The decomposition is balanced — no single story crosses every unit, but the work is distributed sensibly across services aligned with the application design.
