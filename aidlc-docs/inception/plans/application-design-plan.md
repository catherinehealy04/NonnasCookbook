# Application Design Plan — NonnasCookbook

This plan covers high-level component identification, service boundaries, and communication patterns. Detailed business logic and tech-stack specifics will come later (Functional Design and NFR Requirements per unit).

Please answer each question by filling in the letter choice after the `[Answer]:` tag. If none of the options match, choose **X** and describe.

---

## SECTION 1: Backend Architecture Style

## Question 1
What overall architectural style should the backend follow?

A) **Modular monolith** — single FastAPI deployment, but code is organised into independent modules (recipe module, AI extraction module, meal planning module, user module). Easy to deploy, easy to split into services later if needed. *(Recommended for personal projects with <10 contributors)*
B) **Microservices** — backend split into separate services from day one (recipe API service, extraction service, meal planning service). More moving parts but cleanly isolated.
C) **Layered monolith** — single FastAPI deployment with traditional layered architecture (controllers → services → repositories), no hard module boundaries.
X) Other (please describe after [Answer]: tag below)

[Answer]: B, microservices 

---

## SECTION 2: AI Extraction Pipeline Boundary

## Question 2
Where should the AI extraction pipeline (OCR + recipe field extraction + classification + confidence scoring) live?

A) **Same process as the backend** — runs inside the FastAPI app as background tasks. Simplest setup, no extra service to deploy.
B) **Separate worker process, same machine** — runs as a Celery/RQ worker reading from a queue. Backend posts jobs, worker processes them. Better for long-running OCR/AI tasks; doesn't block API requests.
C) **Separate microservice** — fully independent service with its own HTTP API. Backend calls it via HTTP. Most decoupled but adds operational overhead.
X) Other (please describe after [Answer]: tag below)

[Answer]: B, and microservice container 

---

## SECTION 3: Meal Planning Agent Boundary

## Question 3
Where should the AI meal planning agent live? (Note: requirements specify it MUST be separate from the recipe extraction pipeline, but it can still share infrastructure with the backend.)

A) **Module inside the backend monolith** — same deployment, called directly. Separate from the extraction pipeline by code organisation, not by deployment.
B) **Same worker process as extraction pipeline** — both AI services run in the same background worker but as separate code modules.
C) **Separate worker process** — dedicated meal planning worker, distinct from the extraction worker.
D) **Separate microservice** — its own independent service.
X) Other (please describe after [Answer]: tag below)

[Answer]: C 

---

## SECTION 4: Inter-Service Communication

## Question 4
If background workers are used (Q2 / Q3 answers B, C, or D), how should the backend communicate with them?

A) **Message queue** — Redis or RabbitMQ; backend publishes a job, worker consumes and writes results back to the database.
B) **HTTP calls** — backend calls worker services synchronously over HTTP; for long jobs, returns immediately with a job ID and polls for status.
C) **Both** — message queue for AI/background work, HTTP for any direct service-to-service calls.
D) **N/A** — I chose option A in Q2 and Q3 (everything in-process).
X) Other (please describe after [Answer]: tag below)

[Answer]: C

---

## SECTION 5: Frontend Application Structure

## Question 5
How should the Angular frontend be structured?

A) **Single Angular app** — one SPA covering both Admin and Viewer experiences; routes and components show/hide based on the logged-in user's role. *(Recommended — simpler to build and maintain)*
B) **Two separate Angular apps** — one for Admin (review queue, uploads, user management) and one for Viewer (browsing, search, favourites, meal planner). More isolated but duplicates a lot of code.
C) **Single app with feature modules** — one SPA but admin and viewer features are split into lazy-loaded feature modules so admin code isn't shipped to viewers.
X) Other (please describe after [Answer]: tag below)

[Answer]: A

---

## SECTION 6: Custom AI Approach (Deferred Decision from Requirements)

## Question 6
The requirements say "no third-party LLM APIs" — the AI must be custom-built. Which approach fits best?

A) **Self-hosted open-source LLM via Ollama** — run Llama 3, Mistral, or similar locally; use it for both recipe extraction and meal planning. *(Most pragmatic — no API costs, no third-party dependency, works offline, model can be swapped)*
B) **Fine-tuned open-source model** — start with an open-source base model (Llama, Mistral) and fine-tune it on a recipe dataset for better extraction accuracy. Requires building a training set.
C) **Custom-trained from scratch** — train a model specifically for recipe extraction. Most work, most expertise required, hardest to maintain.
D) **Hybrid (Tesseract OCR + classical ML for classification + open-source LLM for extraction structure)** — use the right tool per task instead of one big model.
X) Other (please describe after [Answer]: tag below)

[Answer]: C — RESOLVED to "C with fine-tuning" via clarification 2026-05-02: hybrid pipeline using Tesseract OCR + custom-trained multi-label classifier from scratch + fine-tuned open-source LLM (Mistral/Llama via LoRA) for extraction + RAG-based meal planning agent using same fine-tuned LLM

---

## Question 7
Where should the AI models physically run during MVP (local-only deployment)?

A) **Local Ollama instance** running alongside the app via Docker Compose. *(Recommended for local MVP)*
B) **Local CPU-only inference** using lightweight open-source models (e.g. distilled models) — fits if your machine doesn't have a GPU.
C) **GPU-accelerated local inference** — assumes you have a CUDA/MPS GPU.
X) Other (please describe after [Answer]: tag below)

[Answer]: A

---

## SECTION 7: Database & Storage Patterns

## Question 8
How should file storage (original scans, generated thumbnails) be designed?

A) **Local filesystem with abstraction layer** — files stored under a `storage/` directory; service interface abstracts the storage so it can swap to S3/GCS later without code changes. *(Recommended — local now, cloud later, no rewrite)*
B) **Local filesystem, direct access** — simpler now, requires refactor when moving to cloud.
C) **MinIO container** — S3-compatible local object storage; no abstraction needed because it's the same API as cloud S3.
X) Other (please describe after [Answer]: tag below)

[Answer]: A

---

## SECTION 8: API Style

## Question 9
What API style should the backend expose to the frontend?

A) **REST** — standard FastAPI REST endpoints; simple, well-supported, easy to test. *(Recommended)*
B) **GraphQL** — single endpoint with flexible queries; more powerful but more setup.
C) **REST + WebSocket** for real-time updates (e.g. processing status, review queue updates).
X) Other (please describe after [Answer]: tag below)

[Answer]: A

---

## SECTION 9: Execution Plan (after answers received)

These steps will run after questions are answered and validated:

- [x] Step 1: Analyse answers; resolve any ambiguities with follow-up questions (Q6/Q7 contradiction resolved → C with fine-tuning)
- [x] Step 2: Generate `components.md` — 29 components across 4 services
- [x] Step 3: Generate `component-methods.md` — method signatures for all components plus cross-service data contracts
- [x] Step 4: Generate `services.md` — 4 services with orchestration responsibilities and end-to-end flow diagrams
- [x] Step 5: Generate `component-dependency.md` — dependency matrices, communication patterns, mermaid topology
- [x] Step 6: Generate `application-design.md` — consolidated design with AI/ML detail and traceability matrix
- [x] Step 7: Validate design completeness and consistency — all 10 FR groups and 13 user stories covered
