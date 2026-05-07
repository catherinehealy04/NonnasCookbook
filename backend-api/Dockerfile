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
