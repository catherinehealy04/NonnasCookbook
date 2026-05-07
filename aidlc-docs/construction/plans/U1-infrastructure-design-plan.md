# U1 Backend API — Infrastructure Design Plan

**Unit**: U1 Backend API (`backend-api/`)
**Stage**: Infrastructure Design

**Already defined in U5** (no questions needed — carried from U5 infrastructure design):
- Docker Compose service: `backend-api` — image `backend-api:dev`, port 8000, networks `public-net` / `backend-internal` / `data-net`, volume `recipe-scans:/app/scans:rw`
- Health check: `GET /health/ready` (updated via X-U1-01)
- Environment: all config via `infra/.env` / `infra/.env.example`
- Storage volume: `/app/scans` inside container
- Migrations: dedicated `migrations` service runs `alembic upgrade head` before `backend-api` starts

**Scope of this stage**: U1's own Dockerfile, Python dependency pinning, and Uvicorn startup configuration — the three artefacts not yet specified.

---

## Instructions

Fill in each `[Answer]:` tag. X + description if none fit.

---

## SECTION 1 — Dockerfile Structure

### Question 1
Which Dockerfile structure should the `backend-api/Dockerfile` use?

A) **Single-stage, `python:3.12-slim`** — install deps, copy code, set non-root user, set CMD. Simple; build tools (`gcc`, `libpq-dev` for asyncpg) remain in the final image. Image is larger but fine for a private dev project. *(Simpler — fewer layers to reason about.)*

B) **Multi-stage build** — `builder` stage: `python:3.12-slim` with build tools, compiles asyncpg and other C-extension wheels. `final` stage: `python:3.12-slim`, no build tools, only wheels + source copied from builder. Produces a smaller, cleaner image with no compiler in production. *(Recommended — removes build toolchain from the runtime image; aligns with SECURITY-09 minimal installation.)*

C) **`python:3.12-alpine`** — smallest base; requires more manual build-dep management (`musl-libc` compat issues with asyncpg and some Pydantic extensions). Not recommended for a project using asyncpg.

X) Other (please describe after [Answer]: tag below)

[Answer]: B

---

## SECTION 2 — Python Dependency Pinning Tool

### Question 2
Which tool should pin U1's Python dependencies? All produce a lock file committed to version control (satisfying SECURITY-10 dependency pinning).

A) **`pip-tools` (`pip-compile`)** — `pyproject.toml` lists abstract deps; `pip-compile` generates `requirements.lock` with exact hashes. Simple; no new CLI to learn; integrates cleanly with any Python workflow. *(Well-established; consistent with how U0 may be managed.)*

B) **`uv`** — Astral's modern Python package manager. Dramatically faster than pip; generates `uv.lock`; drop-in pip-compatible; also handles venvs. Growing rapidly in the Python ecosystem. *(Recommended — best-in-class speed for CI; lock file format is stable and well-supported.)*

C) **`poetry`** — manages `pyproject.toml` + `poetry.lock`; opinionated but comprehensive. Heavier tooling; the lock file format is poetry-specific.

X) Other (please describe after [Answer]: tag below)

[Answer]: B

---

## SECTION 3 — Uvicorn Startup Configuration

### Question 3
The `backend-api` Compose service has no `command:` override, so it uses the Dockerfile CMD. What should the Uvicorn startup look like?

**Key constraints already decided**:
- Single asyncio worker (multiple workers would share nothing; asyncpg connections would multiply; no benefit with async)
- Host `0.0.0.0` (required in Docker)
- Port `8000`

**Remaining decision — hot reload for development**:

A) **`CMD` in Dockerfile has no reload; dev reload via a Compose override** — `Dockerfile` CMD:
   ```
   CMD ["uvicorn", "backend_api.main:app", "--host", "0.0.0.0", "--port", "8000"]
   ```
   A `docker-compose.dev.yml` override adds `--reload` and mounts the source directory for live reload:
   ```yaml
   backend-api:
     command: uvicorn backend_api.main:app --host 0.0.0.0 --port 8000 --reload
     volumes:
       - ../backend-api:/app:ro
   ```
   Developer runs `make dev` = `docker compose -f infra/docker-compose.yml -f infra/docker-compose.dev.yml up`. *(Recommended — production image never runs with reload; dev workflow is explicit.)*

B) **`RELOAD` env var controls reload at startup** — entrypoint script reads `RELOAD=true` from `.env` and appends `--reload` to the uvicorn command. No second Compose file needed.

C) **Always reload** — `CMD` includes `--reload` unconditionally. Simple; slightly wasteful in production (Uvicorn's file watcher is harmless but unnecessary).

X) Other (please describe after [Answer]: tag below)

[Answer]: A

---

## Next Steps

Once all answers are filled in, I will generate:
- [x] `aidlc-docs/construction/U1-backend-api/infrastructure-design/infrastructure-design.md`
- [x] `aidlc-docs/construction/U1-backend-api/infrastructure-design/deployment-architecture.md`
