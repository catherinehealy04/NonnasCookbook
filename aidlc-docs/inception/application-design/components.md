# Components — NonnasCookbook

**Architectural Style**: Microservices with shared PostgreSQL + pgvector, Redis queue for async work, Ollama for model serving.

This document defines all components grouped by the service they live in. Each component is a logical unit of responsibility within its service.

---

## Service 1: Backend API (`backend-api`)

The Backend API is a FastAPI application that handles all client-facing HTTP, owns the database, and coordinates background work via the queue.

### C-01: Auth Component
**Purpose**: User authentication and session management.

**Responsibilities**:
- Validate user credentials at login
- Issue and verify JWT access tokens
- Enforce session expiration and logout invalidation
- Apply role-based authorization to every protected route
- Generate and validate invitation tokens for new users

**Interface**: Internal Python module exposed via FastAPI dependency-injection guards (e.g. `Depends(require_admin)`).

---

### C-02: User Management Component
**Purpose**: CRUD operations on user accounts.

**Responsibilities**:
- Create accounts via invitation token
- Activate, deactivate, and re-activate accounts
- Manage user roles (Admin, Viewer)
- Invitation lifecycle (create, send via email, expire, revoke)

**Interface**: REST endpoints under `/api/users/*` and `/api/invitations/*`.

---

### C-03: Recipe Component
**Purpose**: Core recipe data lifecycle.

**Responsibilities**:
- Create, read, update, soft-delete recipes
- Manage Nonna's Collection flag
- Manage recipe categories (many-to-many)
- Calculate ingredient/instruction display formatting
- Enforce review-status transitions (pending → approved/rejected)

**Interface**: REST endpoints under `/api/recipes/*`.

---

### C-04: Search Component
**Purpose**: Full-text search and category filtering across the recipe collection.

**Responsibilities**:
- Compose PostgreSQL full-text search queries (using `tsvector`/`tsquery`)
- Apply category filters (meal type, cuisine, dietary, Nonna's Collection)
- Apply pagination
- Return ranked results with snippets

**Interface**: REST endpoint `/api/search`.

---

### C-05: Upload & Ingestion Component
**Purpose**: Accept scan uploads from Admin and dispatch them for AI processing.

**Responsibilities**:
- Validate file uploads (type, size, magic bytes)
- Persist original scan via Storage Component
- Create a `Recipe` record with `processing_status = pending` and `confidence_score = null`
- Publish an `extraction_job` to the Redis queue with the recipe ID and scan reference

**Interface**: REST endpoint `/api/recipes/upload`.

---

### C-06: Review Workflow Component
**Purpose**: Manage the Admin's review queue for low-confidence extractions.

**Responsibilities**:
- List recipes with status `pending_review`
- Serve side-by-side review payload (extracted fields + scan URL)
- Apply Admin edits and approve / reject / re-process actions
- Re-publishing rejected recipes to the extraction queue with a `reprocess` flag

**Interface**: REST endpoints under `/api/admin/review/*`.

---

### C-07: Favourites Component
**Purpose**: Per-user favourite list management.

**Responsibilities**:
- Add/remove favourites for the current authenticated user
- Return the current user's favourite list with pagination
- Provide favourite-status as a flag on recipe lookups

**Interface**: REST endpoints under `/api/favourites/*`.

---

### C-08: Meal Plan Component
**Purpose**: Coordinate meal plan generation requests and persist results.

**Responsibilities**:
- Validate plan-generation input (occasion, constraints, guest count)
- Publish a `meal_plan_job` to the Redis queue
- Track plan generation status, retrieve completed plans
- Persist saved plans for future retrieval
- Compose response payload (recipe links, rationale, shopping list)

**Interface**: REST endpoints under `/api/meal-plans/*`.

---

### C-09: Storage Component
**Purpose**: Abstraction over file storage for scans and thumbnails.

**Responsibilities**:
- Save uploaded files under content-addressable paths
- Read files for OCR, display, and download
- Generate thumbnails for browse cards
- Expose a stable URL for client retrieval

**Interface**: Internal Python interface `StorageBackend` with implementations: `LocalFilesystemBackend` (MVP), `S3Backend` (future).

---

### C-10: Audit & Logging Component
**Purpose**: Structured logging and security event capture.

**Responsibilities**:
- Configure the logger (JSON-structured output, request IDs, correlation IDs)
- Log all authentication, authorization, and admin actions
- Redact PII and secrets from log output
- Forward logs to a centralized destination (stdout in MVP; future: cloud log service)

**Interface**: Internal logging module imported by all other components.

---

## Service 2: Recipe Extraction Worker (`extraction-worker`)

A separate container that consumes `extraction_job` messages from Redis and runs the AI pipeline.

### C-11: Job Consumer Component
**Purpose**: Pull extraction jobs from the queue and orchestrate the pipeline.

**Responsibilities**:
- Subscribe to the `extraction` queue
- Read scan from Storage by reference
- Drive the OCR → LLM extraction → classifier → confidence-calibrator pipeline
- Write final recipe fields and confidence score back to the database
- Update recipe `processing_status` to `approved` or `pending_review` based on confidence

**Interface**: Background service; no external interface.

---

### C-12: OCR Component
**Purpose**: Convert scan images / PDFs to raw text.

**Responsibilities**:
- Image preprocessing (deskew, denoise, contrast adjustment)
- Run Tesseract OCR
- Return raw text plus per-region confidence

**Interface**: Internal Python module: `ocr.extract(scan_path) -> OcrResult`.

---

### C-13: Extraction LLM Client Component
**Purpose**: Convert raw OCR text into structured recipe fields using a fine-tuned LLM.

**Responsibilities**:
- Call Ollama HTTP API with the fine-tuned recipe-extraction model
- Parse the model output into structured fields (title, ingredients, instructions, servings, prep time, cook time, notes/stories, source attribution, tags)
- Handle malformed responses with retries
- Return per-field extraction confidence (from output structure validity + token-level confidence)

**Interface**: Internal: `extraction_llm.extract(ocr_text) -> ExtractedRecipe`.

---

### C-14: Classification Component
**Purpose**: Multi-label classification of meal type, cuisine, and dietary/allergen labels.

**Responsibilities**:
- Embed the extracted recipe (title + ingredients + instructions)
- Run the custom-trained multi-label classifier (small transformer or logistic-regression-on-embeddings)
- Return a probability score per label per dimension
- Apply per-label thresholds to produce final category assignments

**Interface**: Internal: `classifier.classify(recipe_text) -> CategoryPredictions`.

**Note**: This is the from-scratch trained model — a key portfolio artefact.

---

### C-15: Confidence Calibrator Component
**Purpose**: Combine OCR, extraction, and classification confidences into a single overall recipe confidence score.

**Responsibilities**:
- Aggregate per-field, per-label, and OCR confidences
- Apply a calibrated threshold (learned from labelled examples) to decide auto-accept vs review queue
- Emit per-field flags for the review interface (so Admin sees which fields are most likely wrong)

**Interface**: Internal: `calibrator.calibrate(ocr, extraction, classification) -> ConfidenceReport`.

---

### C-16: Embedding Component
**Purpose**: Generate vector embeddings for newly approved recipes (used by RAG meal planner).

**Responsibilities**:
- Embed approved recipes using a sentence-transformers / open-source embedding model (also via Ollama)
- Persist embeddings to the `pgvector` table for retrieval

**Interface**: Internal: `embedder.embed(recipe) -> Vector`. Triggered after a recipe transitions to `approved`.

---

## Service 3: Meal Planning Worker (`meal-plan-worker`)

A separate container that consumes `meal_plan_job` messages and generates plans using RAG.

### C-17: Plan Job Consumer Component
**Purpose**: Pull meal plan jobs from the queue and orchestrate plan generation.

**Responsibilities**:
- Subscribe to the `meal_plan` queue
- Drive the retriever → planner LLM → shopping list aggregator pipeline
- Write the generated plan (recipe IDs, rationale, shopping list) back to the database
- Update plan status to `complete` or `failed`

**Interface**: Background service; no external interface.

---

### C-18: RAG Retriever Component
**Purpose**: Retrieve candidate recipes from the collection that match the user's plan request.

**Responsibilities**:
- Embed the user's plan request (e.g. "Italian dinner party for 8, two vegetarian guests") via the Embedding Component
- Query `pgvector` for the top-K nearest recipes
- Apply hard filters (only `approved` recipes; honour dietary constraints; cuisine match if specified)
- Return ranked candidate set to the Plan Generator

**Interface**: Internal: `retriever.retrieve(plan_request) -> List[CandidateRecipe]`.

---

### C-19: Plan Generator LLM Client Component
**Purpose**: Generate a coherent meal plan from candidate recipes using the fine-tuned LLM.

**Responsibilities**:
- Construct a prompt including the user's request, constraints, and the retrieved candidate recipes
- Call Ollama with the fine-tuned plan-generation model (could be the same fine-tuned model as extraction or a separately fine-tuned variant)
- Parse the response into a structured plan: chosen recipes, rationale per recipe, plan title, plan summary
- Validate that all chosen recipes exist in the candidate set (no hallucinated recipes)

**Interface**: Internal: `planner.generate(plan_request, candidates) -> MealPlan`.

---

### C-20: Shopping List Aggregator Component
**Purpose**: Combine ingredients across all chosen recipes into a single shopping list, scaled to the requested number of guests.

**Responsibilities**:
- Aggregate identical ingredients across recipes (with quantity unit normalization)
- Scale quantities by the guest-count multiplier
- Return a deduplicated, normalized shopping list

**Interface**: Internal: `shopping_list.aggregate(recipes, guest_count) -> ShoppingList`.

---

## Service 4: Frontend Web Application (`frontend`)

A single Angular SPA with feature modules for Admin and Viewer experiences. Served as static files (Nginx container).

### C-21: Auth Module
**Purpose**: Login, logout, invitation-based registration, route guards.

### C-22: Browse Module
**Purpose**: Recipe list view with category filters, Nonna's Collection toggle, search box, pagination.

### C-23: Recipe Detail Module
**Purpose**: Full recipe view with original scan, favourite toggle, all populated fields.

### C-24: Search Module
**Purpose**: Full-text search input and results display (shared with Browse Module via shared service).

### C-25: Favourites Module
**Purpose**: "My Favourites" view for the current user.

### C-26: Admin Module (lazy-loaded)
**Purpose**: Upload, review queue, side-by-side review interface, user management, invitation management.

### C-27: Meal Planner Module
**Purpose**: Plan request form, plan results display, saved plans.

### C-28: Shared API Client Service
**Purpose**: Single HTTP client wrapper, JWT injection, error handling, retry logic.

### C-29: Shared State Service
**Purpose**: User session state, recently viewed recipes, current filters.

---

## Shared Infrastructure (Not Components — Listed for Completeness)

| Resource | Role |
|---|---|
| **PostgreSQL** | Primary data store (recipes, users, plans, favourites, categories) |
| **pgvector extension** | Vector storage for RAG retrieval |
| **Redis** | Job queue (`extraction`, `meal_plan`) and ephemeral cache |
| **Ollama** | Model serving for fine-tuned LLM(s) and embedding model |
| **Local filesystem** | Scan and thumbnail storage (MVP); abstracted for cloud migration |
| **Nginx** | Static file serving for the Angular SPA |
