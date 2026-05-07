# U1 Backend API — Infrastructure Design

This document specifies the complete build and runtime infrastructure for U1. The Docker Compose service definition lives in U5 (`infra/docker-compose.yml`); this document covers U1's own build artefacts: Dockerfile, dependency management, dev override, and CI configuration.

---

## 1. Dockerfile (Multi-Stage) (Q1:B)

**Build context**: repo root (not `backend-api/`). All `COPY` paths are relative to the repo root. Build command: `docker build -f backend-api/Dockerfile -t backend-api:dev .`

**Key constraint**: `pyproject.toml` declares `shared-contracts = { path = "../shared-contracts", editable = true }` for local dev. In Docker, the builder mirrors the monorepo layout at `/workspace/` so `../shared-contracts` resolves correctly (`/workspace/backend-api/../shared-contracts` = `/workspace/shared-contracts/`). The `--no-editable` flag compiles shared-contracts into site-packages so the `final` stage venv has no external path references.

```dockerfile
# backend-api/Dockerfile
# Build context: repo root — run as: docker build -f backend-api/Dockerfile -t backend-api:dev .

# ─── Stage 1: builder ────────────────────────────────────────────────────────
FROM python:3.12-slim AS builder

RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential \
    libpq-dev \
 && rm -rf /var/lib/apt/lists/*

# Pin uv version — never use 'latest' in Dockerfile (SECURITY-10)
COPY --from=ghcr.io/astral-sh/uv:0.5.14 /uv /usr/local/bin/uv

# Mirror monorepo layout: /workspace/backend-api/ + /workspace/shared-contracts/
# This makes pyproject.toml's path = "../shared-contracts" resolve to /workspace/shared-contracts/ ✓
WORKDIR /workspace
COPY shared-contracts/ ./shared-contracts/

# Copy dep specs first (separate layer — only rebuilds when lock file changes)
COPY backend-api/pyproject.toml backend-api/uv.lock ./backend-api/

WORKDIR /workspace/backend-api
# --no-editable: installs shared-contracts as a wheel in site-packages, not an editable .pth link.
# This makes /workspace/backend-api/.venv fully self-contained — final stage needs no shared-contracts/ dir.
RUN uv sync --frozen --no-dev --compile-bytecode --no-editable

# ─── Stage 2: final ──────────────────────────────────────────────────────────
FROM python:3.12-slim AS final

# Non-root user (SECURITY-09)
RUN groupadd -r appgroup && useradd -r -g appgroup -d /app appuser

WORKDIR /app

# Self-contained venv — shared-contracts is a wheel in site-packages, no external path refs
COPY --from=builder /workspace/backend-api/.venv /app/.venv

# Application source (all paths relative to repo root build context)
COPY --chown=appuser:appgroup backend-api/backend_api/ ./backend_api/
COPY --chown=appuser:appgroup backend-api/alembic/     ./alembic/
COPY --chown=appuser:appgroup backend-api/alembic.ini  ./

ENV PATH="/app/.venv/bin:$PATH"
ENV PYTHONUNBUFFERED=1
ENV PYTHONDONTWRITEBYTECODE=1

USER appuser

# Single asyncio worker; no --reload in production (Q3:A)
CMD ["uvicorn", "backend_api.main:app", "--host", "0.0.0.0", "--port", "8000"]
```

**Why `--no-editable`**: The `editable = true` source in `pyproject.toml` installs shared-contracts via a `.pth` file pointing to the source directory — appropriate for local dev iteration. In Docker, `--no-editable` overrides this and installs a proper wheel, so the `final` stage venv works without `/workspace/shared-contracts/` present.

**Why `PYTHONUNBUFFERED=1`**: Ensures structlog JSON output is flushed immediately to stdout.

**Why `PYTHONDONTWRITEBYTECODE=1`**: Prevents `.pyc` files being written at runtime; they were already compiled by `--compile-bytecode` in the builder.

---

## 2. `backend-api/Dockerfile.dockerignore`

**File location**: `backend-api/Dockerfile.dockerignore` (NOT `backend-api/.dockerignore`).

BuildKit (Docker 23+, enabled by default) automatically uses `<Dockerfile>.dockerignore` when building with `-f backend-api/Dockerfile`. Patterns are relative to the build context root (repo root). This file does not affect other `docker build` calls in the repo.

```
# backend-api/Dockerfile.dockerignore
# Applied by BuildKit when building with: docker build -f backend-api/Dockerfile ...
# All paths are relative to the build context root (repo root).

# Exclude backend-api development/build artifacts
backend-api/.venv/
backend-api/.uv-cache/
backend-api/**/__pycache__/
backend-api/**/*.pyc
backend-api/**/*.pyo
backend-api/.pytest_cache/
backend-api/.hypothesis/
backend-api/.coverage
backend-api/htmlcov/
backend-api/**/*.egg-info/
backend-api/dist/

# Exclude repo-level noise
.git/
.gitignore
**/*.md

# NOTE: shared-contracts/ and backend-api/ source ARE intentionally included.
# Do NOT add glob patterns that would exclude them — the builder stage needs both.
```

The `uv.lock` file is included (builder stage uses it with `--frozen`).

---

## 3. Python Dependency Management with `uv` (Q2:B)

### `pyproject.toml` structure

```toml
# backend-api/pyproject.toml
[project]
name = "backend-api"
version = "0.1.0"
requires-python = "==3.12.*"
dependencies = [
    "fastapi>=0.115",
    "uvicorn[standard]>=0.32",
    "sqlalchemy[asyncio]>=2.0",
    "asyncpg>=0.30",
    "pgvector>=0.3",
    "alembic>=1.14",
    "pydantic-settings>=2.7",
    "passlib[argon2]>=1.7",
    "PyJWT>=2.10",
    "slowapi>=0.1.9",
    "limits>=3.0",
    "structlog>=25.0",
    "redis[asyncio]>=5.0",
    "httpx>=0.28",
    "aiofiles>=24.0",
]

[dependency-groups]
dev = [
    "pytest>=8.3",
    "pytest-asyncio>=0.25",
    "pytest-benchmark>=5.0",
    "hypothesis>=6.120",
    "testcontainers[postgres,redis]>=4.8",
    "anyio[trio]>=4.0",
    "coverage[toml]>=7.0",
]

[tool.uv]
# shared-contracts is the local U0 package (monorepo sibling)
# Resolved relative to the workspace root at install time
[tool.uv.sources]
shared-contracts = { path = "../shared-contracts", editable = true }

[tool.pytest.ini_options]
asyncio_mode = "auto"
testpaths = ["backend_api/tests"]

[tool.coverage.run]
source = ["backend_api"]
omit = ["backend_api/tests/*"]
```

**Note on `shared-contracts`**: `editable = true` is correct for local development (fast iteration without reinstalling). In Docker, the builder uses `uv sync --no-editable` which compiles it into site-packages instead — the final-stage venv needs no external path. See Section 1 (Dockerfile) and Section 5 for the full explanation.

### Key `uv` commands

```bash
# Update lock file after changing pyproject.toml
uv lock

# Install all deps (including dev) into local venv
uv sync

# Install production deps only (mirrors Dockerfile)
uv sync --no-dev

# Run a command inside the project venv without activating
uv run pytest

# Add a new dependency
uv add fastapi
uv lock  # regenerate lock file
```

---

## 4. Uvicorn Startup (Q3:A)

### Production (Dockerfile CMD)

```
CMD ["uvicorn", "backend_api.main:app", "--host", "0.0.0.0", "--port", "8000"]
```

Single worker. No reload. No process manager (Uvicorn manages one process; Docker Compose handles restart via `restart: unless-stopped`).

### Development override (`infra/docker-compose.dev.yml`)

```yaml
# infra/docker-compose.dev.yml
# Usage: docker compose -f infra/docker-compose.yml -f infra/docker-compose.dev.yml up
# Never used in production — dev overlay only.

services:
  backend-api:
    command: >
      uvicorn backend_api.main:app
      --host 0.0.0.0
      --port 8000
      --reload
      --reload-dir /app/backend_api
    volumes:
      # Mount source read-only for live reload; never writable from container
      - ../backend-api/backend_api:/app/backend_api:ro
      - ../backend-api/alembic:/app/alembic:ro
```

`--reload-dir /app/backend_api` scopes the file watcher to the application package only — avoids spurious reloads from log files or venv churn.

**Makefile target** (added to `infra/Makefile`):
```makefile
COMPOSE_DEV := $(COMPOSE) -f infra/docker-compose.dev.yml

dev: check-env          ## Start stack with backend hot-reload
	$(COMPOSE_DEV) up

dev-down:               ## Stop dev stack
	$(COMPOSE_DEV) down
```

---

## 5. Build Context for Shared Contracts

The canonical Dockerfile (Section 1) is the single source of truth. This section summarises how the layout works for reference.

**Why build from the repo root**: `pyproject.toml` declares `shared-contracts = { path = "../shared-contracts" }`. The path is relative to `backend-api/`. In Docker, the builder mirrors this at `/workspace/backend-api/` + `/workspace/shared-contracts/`, so `../shared-contracts` resolves correctly inside the container.

**Why `--no-editable` is essential**: Without it, `uv sync` installs shared-contracts as an editable package via a `.pth` file pointing to `/workspace/shared-contracts/`. That path exists in the `builder` stage but not in the `final` stage (only `.venv/` is copied). The `--no-editable` flag installs shared-contracts as a compiled wheel in `site-packages`, making the venv fully self-contained.

**Makefile build target**:

```makefile
# infra/Makefile — build target
build-backend-api: check-env    ## Build backend-api Docker image from repo root
	docker build \
	  -f backend-api/Dockerfile \
	  --build-arg BUILDKIT_INLINE_CACHE=1 \
	  -t backend-api:dev \
	  .   # build context = repo root; includes shared-contracts/ and backend-api/
```

The U5 `docker-compose.yml` uses `image: ${BACKEND_API_IMAGE:-backend-api:dev}` and is not affected by this build command.

---

## 6. `.env.example` additions for U1

These vars are added to `infra/.env.example` (appending to what U5 already generated):

```bash
# ─── U1 Backend API ──────────────────────────────────────────────────────────
DATABASE_URL=postgresql+asyncpg://nonnas:CHANGE_ME@postgres:5432/nonnas_cookbook?ssl=prefer
DATABASE_URL_RAW=postgresql://nonnas:CHANGE_ME@postgres:5432/nonnas_cookbook
JWT_SECRET_KEY=CHANGE_ME_min_32_chars
INTERNAL_TOKEN=CHANGE_ME_min_32_chars
CORS_ORIGINS=http://localhost:4200
LOG_FORMAT=console
LOG_LEVEL=INFO
STORAGE_ROOT=/app/scans
MAX_UPLOAD_BYTES=52428800
MAX_UPLOAD_FILES=10
```

`DATABASE_URL_RAW` is needed by `asyncpg.connect()` in the `/health/ready` endpoint (DP-U1-HEALTH-01 — raw DSN, not the SQLAlchemy variant).

---

## 7. Security Compliance (SECURITY-10)

| Requirement | Implementation |
|---|---|
| Dependency pinning | `uv.lock` committed to version control; `uv sync --frozen` in Dockerfile |
| Vulnerability scanning | `uv audit` step in CI (checks `uv.lock` against OSV database) — see CI config below |
| No unused deps | `uv` reports unused direct deps; review at each `uv add` |
| Pinned base image | `python:3.12-slim` (pinned major+minor) and `ghcr.io/astral-sh/uv:0.5.14` (exact version) |
| No `latest` tags | Enforced by Dockerfile review; CI lint step can detect `latest` tags |
| No build tools in runtime | Multi-stage build ensures `build-essential` and `libpq-dev` are in builder only |

---

## 8. CI Configuration Sketches

### Fast CI (`ci/fast.yml`)

```yaml
name: U1 Fast CI
on: [push]
jobs:
  fast:
    runs-on: ubuntu-latest
    defaults:
      run:
        working-directory: backend-api
    steps:
      - uses: actions/checkout@v4
      - uses: astral-sh/setup-uv@v4
        with:
          version: "0.5.14"
      - run: uv sync --frozen
      - run: uv audit                          # SECURITY-10 vulnerability scan
      - run: uv run pytest backend_api/tests/unit/ -v --hypothesis-seed=0
```

### Integration CI (`ci/integration.yml`)

```yaml
name: U1 Integration CI
on:
  push:
    branches: [main]
  pull_request:

jobs:
  integration:
    runs-on: ubuntu-latest
    defaults:
      run:
        working-directory: backend-api
    steps:
      - uses: actions/checkout@v4
      - uses: astral-sh/setup-uv@v4
        with:
          version: "0.5.14"
      - run: uv sync --frozen
      - run: uv run pytest backend_api/tests/integration/ -v
               --hypothesis-seed=0
               --benchmark-warmup=on
               --benchmark-min-rounds=5
```

Both CI jobs run without a pre-existing DB — `testcontainers` provisions ephemeral Postgres + Redis containers per session.
