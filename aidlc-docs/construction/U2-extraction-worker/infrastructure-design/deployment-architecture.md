# U2 Extraction Worker — Deployment Architecture

---

## 1. Dockerfile

**Location**: `extraction-worker/Dockerfile`
**Build context**: repo root (same convention as U1) — required so `COPY shared-contracts/` is available within the build context.

```dockerfile
# syntax=docker/dockerfile:1

# ── Stage 1: dependency resolution ──────────────────────────────────────────
FROM python:3.12-slim-bookworm AS builder

RUN pip install --no-cache-dir uv

WORKDIR /workspace
COPY shared-contracts/ ./shared-contracts/
COPY extraction-worker/pyproject.toml extraction-worker/uv.lock ./extraction-worker/
WORKDIR /workspace/extraction-worker
RUN uv sync --frozen --no-dev --compile-bytecode --no-editable

# ── Stage 2: runtime ─────────────────────────────────────────────────────────
FROM python:3.12-slim-bookworm AS runtime

# System dependencies: OCR engine, PDF rasteriser, OpenCV runtime
RUN apt-get update && apt-get install -y --no-install-recommends \
    tesseract-ocr \
    tesseract-ocr-eng \
    tesseract-ocr-ita \
    poppler-utils \
    libgl1 \
    curl \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /workspace/extraction-worker

# Copy installed virtual environment from builder
COPY --from=builder /workspace/extraction-worker/.venv ./.venv

# Copy application source
COPY extraction-worker/ ./

ENV PATH="/workspace/extraction-worker/.venv/bin:$PATH"
ENV PYTHONUNBUFFERED=1

# Startup guard: refuses to run in stub mode when ENVIRONMENT=production
# (enforced in main.py — not a Dockerfile ENV, just documented here)

CMD ["python", "-m", "extraction_worker.main"]
```

**`.dockerignore`** (`extraction-worker/Dockerfile.dockerignore` — loaded by BuildKit from the Dockerfile path):

```
# Repo-root-relative patterns (build context = repo root)
**/__pycache__
**/*.pyc
**/.pytest_cache
**/.mypy_cache
**/.ruff_cache
aidlc-docs/
.git/
ml-training/models/
infra/
frontend/
backend-api/
meal-plan-worker/
```

---

## 2. Build Context and Multi-Package Layout

The repo-root build context mirrors U1's approach:

```
repo root  (build context)
├── shared-contracts/          ← COPY shared-contracts/ ./shared-contracts/
├── extraction-worker/
│   ├── Dockerfile             ← dockerfile path for Compose
│   ├── Dockerfile.dockerignore
│   ├── pyproject.toml
│   ├── uv.lock
│   └── extraction_worker/     ← application source
└── ...
```

`uv sync --no-editable` installs shared-contracts as a regular (non-editable) wheel in the image, matching U1's pattern. Local development uses the editable path source declared in `[tool.uv.sources]`.

**Path dependency requirement**: `extraction-worker/pyproject.toml` must declare the shared-contracts dependency using the relative path `../shared-contracts` (e.g. `shared-contracts = { path = "../shared-contracts", editable = true }`). After the `WORKDIR /workspace/extraction-worker` switch in the builder stage, `../shared-contracts` resolves to `/workspace/shared-contracts/` — exactly where the `COPY` placed it. If the path in `pyproject.toml` differs from this layout, `uv sync --frozen` will fail at build time.

---

## 3. U5 Files Modified by U2

The following existing U5-owned files require changes to integrate U2:

| File | Change |
|---|---|
| `infra/docker-compose.yml` | Add `extraction-worker` service definition (Section 1 of infrastructure-design.md) |
| `infra/docker-compose.with-ollama.yml` | Add `extraction-worker.depends_on.ollama-init` overlay (Section 2) |
| `infra/docker-compose.limits.yml` | Add `extraction-worker` resource limits (Section 3) |
| `infra/initdb/02-readonly-role.sh` | New file — creates `reader` Postgres role via shell script (Section 4) |
| `infra/.env.example` | Append U2 env vars (Section 6) |
| `Makefile` | Add U2-specific targets (Section 4 below) |

---

## 4. Makefile Targets

Append to the repo-root `Makefile`:

```makefile
## ── U2 Extraction Worker ────────────────────────────────────────────────────

build-extraction-worker:
	docker build \
	  -f extraction-worker/Dockerfile \
	  -t extraction-worker:latest \
	  .

shell-extraction:
	$(COMPOSE) exec extraction-worker /bin/bash

logs-extraction:
	$(COMPOSE) logs -f extraction-worker
```

---

## 5. Startup Sequence (U2 in the full stack)

```
postgres (healthy)
    │
    ▼
migrations (completed successfully)   redis (healthy)
    │                                     │
    └────────────────┬────────────────────┘
                     ▼
           extraction-worker starts
                     │
                     ├── [MODEL_MODE=stub]   startup < 5s
                     │   health/ready → 200 immediately
                     │
                     └── [MODEL_MODE=strict + with-ollama profile]
                             │
                             ├── waits for ollama-init (model pull complete)
                             ├── loads classifier artefact from /artefacts
                             └── health/ready → 200 after model loaded (~30–60s)
```

---

## 6. CI Integration

U2's tests use the same CI split established for U1:

| CI job | File | Trigger | What runs |
|---|---|---|---|
| Fast (unit) | `ci/fast.yml` | Every push | `uv sync` → `uv audit` → pytest unit tests (stub, no containers). **Note**: `uv audit` requires uv ≥ 0.5.0; if your uv version predates this, substitute `pip-audit` or remove the audit step until uv is upgraded. Verify against the version pinned in `.github/workflows/` or `ci/`. |
| Integration | `ci/integration.yml` | PR / main | testcontainers Postgres + Redis + `MODEL_MODE=stub` → U2 integration tests |
| Full | `ci/full.yml` (future) | Nightly / pre-release | Real Ollama + trained artefacts + `MODEL_MODE=strict` |

The fast job for U2 is added to `ci/fast.yml` as a new job step. The integration job is added to `ci/integration.yml` similarly. Both inherit the uv caching and shared-contracts install pattern from U1's CI definitions.
