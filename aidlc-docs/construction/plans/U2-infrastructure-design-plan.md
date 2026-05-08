# U2 Extraction Worker — Infrastructure Design Plan

**Unit**: U2 Extraction Worker (`extraction-worker/`)
**Design sources**:
- `aidlc-docs/construction/U2-extraction-worker/functional-design/`
- `aidlc-docs/construction/U2-extraction-worker/nfr-requirements/`
- `aidlc-docs/construction/U2-extraction-worker/nfr-design/`
- `aidlc-docs/construction/U5-infrastructure/infrastructure-design/` (existing network topology)

**Note**: U5's Compose stack and network topology are already defined. U2's infrastructure design specifies the extraction-worker service definition, Dockerfile, and how it slots into the existing stack. Most networking decisions are inherited from U5.

---

## Plan Steps

- [x] **Step 1** — Answer clarifying questions (see below)
- [x] **Step 2** — Generate `infrastructure-design.md` (service definition, volumes, env vars, health check)
- [x] **Step 3** — Generate `deployment-architecture.md` (Dockerfile, Compose integration, build context)

---

## Clarifying Questions

Please fill in each `[Answer]:` tag and reply.

---

### Q1 — Postgres read-only role

U2 requires a read-only Postgres DSN (`DATABASE_URL_READONLY`). Should U5's init SQL create a dedicated read-only Postgres role, or should U2 use the same application credentials as U1 (which has full write access)?

A) Create a dedicated `reader` role in `infra/initdb/02-readonly-role.sql` — grants `SELECT` on all tables in the `public` schema; U2's `DATABASE_URL_READONLY` points to this role. More correct from a least-privilege standpoint.
B) U2 reuses the same Postgres credentials as U1 — simpler, but the "read-only" constraint is only enforced by convention (not by the database). Document as a known limitation.
C) Use Postgres row-level security or a view-based approach — overkill for this project

[Answer Q1]: A. U2’s whole design depends on the invariant that it can read Postgres but cannot mutate it, so the database should enforce that with a dedicated read-only role. Reusing U1 credentials would weaken the single-writer guarantee.

---

### Q2 — Model artefact storage

The classifier artefact (produced by U6) must be accessible to the extraction-worker at runtime. How should artefacts be provided?

A) Named Docker volume `model-artefacts` — U6's training runner container writes artefacts here; U2 mounts it read-only. Works fully within Docker Compose; no host filesystem dependency.
B) Host bind mount (`./ml-training/models:/artefacts:ro`) — artefacts are read directly from the `ml-training/` directory on the developer's machine. Simple; no volume management needed; artefacts are visible alongside training code.
C) The artefact path is configurable via `MODEL_ARTEFACTS_PATH` env var — supports both A and B without hardcoding; default to the host bind mount path for simplicity.

[Answer Q2]: C. Make MODEL_ARTEFACTS_PATH configurable so the project can support both a Docker volume and a local bind mount. For developer simplicity, defaulting to the host bind mount is fine, while still leaving room for a named volume later.

---

### Q3 — Dockerfile base image

U2 requires `tesseract-ocr`, `poppler-utils`, and `libgl1` installed via `apt-get`. What base image should the Dockerfile use?

A) `python:3.12-slim-bookworm` — minimal Debian 12 base; same family as U1's image; requires `apt-get install` for system deps (Tesseract, poppler)
B) `python:3.12-bookworm` — full Debian 12 base; larger but avoids some apt dependency edge cases with OpenCV
C) A pre-built OCR image (e.g. `tesseractshadow/tesseract4rest` or similar) — saves build time but less control over Python version and may not match the project's uv-based workflow

[Answer Q3]: A. python:3.12-slim-bookworm is the best default: smaller, Debian-based, compatible with apt-get, and consistent with a clean uv-based Python workflow. Install tesseract-ocr, tesseract-ocr-eng, tesseract-ocr-ita, poppler-utils, and libgl1 explicitly.

---

### Q4 — Compose service restart and `with-ollama` profile

In `MODEL_MODE=stub` (default dev), the extraction-worker starts without Ollama. When `MODEL_MODE=strict` (full dev), it needs Ollama running first.

A) extraction-worker always starts with `restart: unless-stopped`; `depends_on` includes `redis`, `postgres`, and `migrations`; Ollama dependency is added only via the `with-ollama` profile override (`docker-compose.with-ollama.yml`) — matching the pattern already established in U5
B) extraction-worker has a single Compose definition that always depends on Ollama (always requires `make up-full`); simpler but forces Ollama even in stub-mode development
C) Same as A, but also add a `depends_on: ollama-init` (condition: `service_completed_successfully`) in the with-ollama override, ensuring models are pulled before the worker starts

[Answer Q4]: C. It keeps stub-mode development lightweight while making strict/full mode safer. The worker should not start in strict mode until Ollama is running and the required models have been pulled by ollama-init.

---
