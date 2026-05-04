# Requirements Document — NonnasCookbook

## Intent Analysis Summary

| Attribute | Value |
|---|---|
| **Project Name** | NonnasCookbook |
| **Request Type** | New Project (Greenfield) |
| **Scope** | System-wide — multiple components |
| **Complexity** | Complex |
| **Depth** | Comprehensive |

**User Request Summary**: Build a digital recipe management system that digitizes a large collection of physical recipes (500+ items) from mixed sources (handwritten, printed, magazine cut-outs) using a custom-built AI pipeline. The system will serve a small group of family and friends with role-based access, support full-text search and multi-category classification, provide an admin-controlled review workflow for AI-extracted content, allow users to favourite recipes, and include an AI meal planning agent that generates meal plans (e.g. dinner parties, goal-based menus) from the recipe collection.

---

## Functional Requirements

### FR-01: Recipe Ingestion & AI Extraction

- **FR-01.1** Admin users MUST be able to upload scanned recipe images (JPEG, PNG, PDF) through the admin interface.
- **FR-01.2** The system MUST process uploaded scans using OCR (Optical Character Recognition) to extract raw text.
- **FR-01.3** An AI/LLM pipeline MUST structure extracted text into standardized recipe fields: title, ingredients, instructions, servings, prep time, cook time, notes/stories, source attribution, and tags.
- **FR-01.4** The AI pipeline MUST produce a confidence score for each extraction. Extractions below a configurable confidence threshold MUST be routed to the human review queue.
- **FR-01.5** High-confidence extractions MAY be auto-accepted and saved without manual review.
- **FR-01.6** The system MUST store the original scan file alongside the digitized recipe record.
- **FR-01.7** Batch upload (multiple scans in one session) is a **post-MVP** feature.

### FR-02: Recipe Data Model

Each recipe record MUST capture the following fields:

| Field | Description | Required |
|---|---|---|
| Title | Recipe name | Yes |
| Ingredients | Structured list (ingredient, quantity, unit) | Yes |
| Instructions | Step-by-step preparation method | Yes |
| Categories | Multi-value: meal type, cuisine type, dietary/allergen labels | Yes |
| Servings | Number of servings | No |
| Prep Time | Preparation time | No |
| Cook Time | Cooking time | No |
| Notes / Stories | Personal notes, memories, family stories about the recipe | No |
| Source Attribution | Original source (person, book, magazine) | No |
| Date Added | Timestamp when digitized | Yes (auto) |
| Original Scan | Reference to stored original image/PDF | Yes (if scanned) |
| Tags | Free-form labels for additional discoverability | No |
| Review Status | pending_review / approved / rejected | Yes (auto) |
| Confidence Score | AI extraction confidence (0.0–1.0) | Yes (auto) |
| Nonna's Collection | Boolean flag — true if recipe is from the original inherited collection | Yes (default: false) |

### FR-03: Multi-Category Classification

- **FR-03.1** The AI pipeline MUST automatically assign recipes to one or more categories at digitization time.
- **FR-03.2** The system MUST support all of the following category dimensions simultaneously:
  - **Meal type**: breakfast, lunch, dinner, dessert, snack, drink, appetizer, side dish
  - **Cuisine type**: Italian, Irish, French, American, Mediterranean, Asian, Mexican, and others as applicable
  - **Dietary / allergen labels**: vegetarian, vegan, gluten-free, dairy-free, nut-free, and others
- **FR-03.3** A recipe MUST be able to belong to multiple categories across any and all dimensions (many-to-many).
- **FR-03.4** Admin users MUST be able to manually add, remove, or correct category assignments on any recipe.
- **FR-03.5** The category list MUST be extensible — admin users MUST be able to add new categories without code changes.

### FR-04: Search & Discovery

- **FR-04.1** The system MUST provide full-text search across all recipe fields: title, ingredients, instructions, notes/stories, source attribution, and tags.
- **FR-04.2** Users MUST be able to filter recipes by category (any combination of meal type, cuisine, dietary labels).
- **FR-04.3** Users MUST be able to browse recipes by category without using the search box.
- **FR-04.4** Search results MUST display recipe title, a summary of categories, and a thumbnail of the original scan (if available).
- **FR-04.5** Search MUST return results quickly (target: under 2 seconds for up to 500 recipes).

### FR-05: Review & Correction Workflow

- **FR-05.1** Low-confidence AI extractions MUST enter a **Pending Review** queue visible only to admin users.
- **FR-05.2** The review interface MUST show a **side-by-side view**: original scan on one side, extracted recipe fields on the other.
- **FR-05.3** Admin users MUST be able to edit any field in the extracted recipe directly in the review interface.
- **FR-05.4** Admin users MUST be able to approve or reject a pending recipe from the review interface.
- **FR-05.5** Rejected recipes MUST remain in the system for reference but MUST NOT appear in public browsing or search.
- **FR-05.6** Admin users MUST be able to re-submit a rejected recipe for re-processing by the AI pipeline.

### FR-06: Recipe Browsing & Display

- **FR-06.1** All authenticated users (and unauthenticated viewers if applicable) MUST be able to browse approved recipes.
- **FR-06.2** Each recipe detail page MUST display all populated fields including the original scan image.
- **FR-06.3** The recipe list/browse page MUST support pagination or infinite scroll for large collections (500+ recipes).
- **FR-06.4** The original scan image MUST be viewable in full resolution from the recipe detail page.

### FR-07: User Management & Access Control

- **FR-07.1** The system MUST support multiple user accounts with the following roles:
  - **Admin**: Full access — upload, review, edit, delete, manage users, manage categories
  - **Viewer**: Read-only access — browse and search approved recipes
- **FR-07.2** Only one admin account exists in MVP (the project owner). Additional admin accounts are a post-MVP option.
- **FR-07.3** Viewer accounts MUST require an invitation or admin approval to join (not open self-registration in MVP).
- **FR-07.4** All write and admin operations MUST be protected by server-side role checks.
- **FR-07.5** Unauthenticated (anonymous) access is NOT supported in MVP — all users must log in.

### FR-08: Original Scan Preservation

- **FR-08.1** The original scan file (image or PDF) MUST be stored permanently and associated with its recipe record.
- **FR-08.2** The original scan MUST remain accessible even if the recipe is edited or re-processed.
- **FR-08.3** The system MUST display the original scan on the recipe detail page.

### FR-09: Favourite Recipes

- **FR-09.1** All authenticated users MUST be able to mark any approved recipe as a favourite.
- **FR-09.2** Favourites are per-user — each user has their own independent list of favourited recipes.
- **FR-09.3** Users MUST be able to view a filtered list of their favourited recipes.
- **FR-09.4** Users MUST be able to remove a recipe from their favourites.
- **FR-09.5** Recipe cards in browse/search views MUST display a visual indicator (e.g. heart icon) showing whether the recipe is favourited by the current user.

### FR-10: AI Meal Planning Agent

- **FR-10.1** The system MUST include an AI meal planning agent that generates meal plans using recipes from the collection.
- **FR-10.2** Users MUST be able to specify the type of meal plan they want. Supported plan types in MVP:
  - **Dinner party**: Generate a multi-course menu suitable for hosting guests (appetiser, main, dessert)
  - **Goal-based**: Generate a plan based on a stated goal or constraint (e.g. "vegetarian week", "use chicken", "Italian night", "meals under 30 minutes")
- **FR-10.3** Users MUST be able to specify constraints for the plan, including: number of people, dietary restrictions, cuisine preferences, available ingredients, time constraints.
- **FR-10.4** The meal planning agent MUST only suggest recipes that exist in the approved recipe collection.
- **FR-10.5** The generated meal plan MUST include: recipe names (linked to their detail pages), a brief rationale for why each recipe was chosen, and a combined ingredient list (shopping list) for all recipes in the plan.
- **FR-10.6** Users MUST be able to save a generated meal plan for future reference.
- **FR-10.7** The meal planning agent MUST be built as a separate, independent service from the recipe extraction AI pipeline.

---

## Non-Functional Requirements

### NFR-01: Technology Stack

| Layer | Technology |
|---|---|
| Backend | Python (FastAPI recommended for async performance and modern API design) |
| Frontend | Angular (TypeScript) |
| Database | PostgreSQL (relational, supports full-text search, JSON fields for flexible data) |
| File Storage | Local filesystem for MVP; designed to migrate to cloud object storage (S3/GCS) |
| AI/OCR Pipeline | Tesseract OCR + custom-built extraction and classification pipeline (no third-party LLM APIs) |
| Meal Planning Agent | Custom-built AI agent using the recipe collection as its knowledge base |
| PBT Framework | Hypothesis (Python) |
| Search | PostgreSQL full-text search for MVP; designed to migrate to Elasticsearch if needed |

> **Note on Custom AI**: The user has specified that all AI components must be custom-built rather than using third-party APIs (e.g. OpenAI). The specific approach — whether that means fine-tuning an open-source model, using a self-hosted model via Ollama, or training a pipeline from scratch — will be determined during the NFR Requirements and Application Design phases. This is a significant architectural decision that affects complexity and timeline.

### NFR-02: Performance

- **NFR-02.1** Search queries MUST return results within 2 seconds for a collection of up to 500 recipes.
- **NFR-02.2** Recipe detail pages MUST load within 3 seconds under normal conditions.
- **NFR-02.3** AI extraction processing time is allowed to be asynchronous (background job); the user MUST receive feedback that processing is in progress.

### NFR-03: Scalability

- **NFR-03.1** The data model and storage design MUST support growth to 5,000+ recipes without schema changes.
- **NFR-03.2** File storage MUST be designed to be replaceable with cloud object storage without application code changes (abstraction layer).
- **NFR-03.3** The application MUST be containerized (Docker) to support future cloud deployment.

### NFR-04: Deployment (MVP)

- **NFR-04.1** MVP deployment target: local machine using Docker Compose.
- **NFR-04.2** The system MUST be designed for future migration to a public hosting platform (Railway, Render, or Fly.io recommended for cost-effectiveness).
- **NFR-04.3** Environment-specific configuration (database URLs, API keys, secrets) MUST use environment variables — never hardcoded.

### NFR-05: Security

All SECURITY extension rules (SECURITY-01 through SECURITY-15) are enabled and enforced as blocking constraints. Key implications for this project:

- Passwords hashed with bcrypt or Argon2 (SECURITY-12)
- JWT tokens with server-side validation on every request (SECURITY-08)
- All API inputs validated and sanitized (SECURITY-05)
- HTTP security headers on all web responses (SECURITY-04)
- No secrets in source code — use environment variables or secrets manager (SECURITY-12)
- Structured logging with no PII in log output (SECURITY-03)
- Error responses return generic messages (SECURITY-09)
- Rate limiting on authentication endpoints (SECURITY-11)
- Dependency lock file committed to version control (SECURITY-10)

### NFR-06: Property-Based Testing

All PBT extension rules (PBT-01 through PBT-10) are enabled and enforced. Key PBT targets for this project:

- Recipe serialization/deserialization round-trips (PBT-02)
- Search result invariants: returned recipes always belong to queried category, count never exceeds total (PBT-03)
- Category assignment idempotency: assigning the same category twice yields the same result (PBT-04)
- Confidence score range invariant: always in [0.0, 1.0] (PBT-03)
- AI extraction output structure invariants (PBT-03)
- Framework: **Hypothesis** (Python)

### NFR-07: Usability

- **NFR-07.1** The UI MUST be clean, simple, and navigable by non-technical family members.
- **NFR-07.2** The recipe browse/search interface MUST be the primary landing page after login.
- **NFR-07.3** The admin review queue MUST be clearly separated from the public recipe browsing experience.

### NFR-08: Maintainability

- **NFR-08.1** Backend code MUST follow standard Python project structure with clear separation of concerns (API layer, service layer, data layer).
- **NFR-08.2** The AI extraction pipeline MUST be replaceable — it MUST be abstracted behind a service interface so the underlying model can be swapped.
- **NFR-08.3** The project MUST include a README with local setup instructions.

---

## Out of Scope — Post-MVP

The following items were identified but are explicitly deferred:

| Feature | Reason for Deferral |
|---|---|
| User self-registration / public sign-up | MVP is family/friends only; invite model sufficient |
| Public browsing (unauthenticated) | Future phase once collection is mature |
| User-contributed recipe uploads (non-admin) | Explicitly deferred by user |
| Batch scan import | Not needed for initial digitization workflow |
| Cloud deployment | Local MVP first; migrate when ready |
| Advanced search engine (Elasticsearch) | PostgreSQL full-text search sufficient for MVP scale |
| Mobile app | Not mentioned for MVP |
| Recipe sharing / export | Future feature |

---

## Future Roadmap Notes

- **Public hosting**: Railway, Render, or Fly.io are recommended for cost-effective first cloud deployment. These support Docker and have free tiers. Estimated migration effort: low (Docker Compose → platform deploy config).
- **User contributions**: The data model should be designed from the start to support a `submitted_by` field on recipes, even if the UI for user uploads is post-MVP.
- **Public access**: The authentication system should support a "public viewer" role or unauthenticated read access as a future toggle, without requiring a full redesign.
- **Scale**: At 500+ recipes in the initial batch, the system must handle this volume comfortably at launch, not just eventually.
