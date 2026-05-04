# U5 Infrastructure — Infrastructure Design

**Unit**: U5 Infrastructure (`infra/`)
**Approved**: 2026-05-04
**Answers**: Q1=A (per-service log rotation), Q2=A (manual `make backup`)

This document is the single source of truth for `infra/docker-compose.yml` and all supporting configuration files. Code Generation for U5 produces the actual files; this document specifies exactly what each file must contain.

**Path convention**: All `docker compose` commands are run from the **repo root** using `--project-directory infra -f infra/docker-compose.yml`. This tells Compose to resolve relative paths (volumes, `env_file`, bind-mounts) relative to `infra/`. The Makefile at the repo root encapsulates this via the `COMPOSE` variable; never run `docker compose` bare from the repo root without it.

---

## 1. `infra/docker-compose.yml` — Full Specification

### Top-level structure

```yaml
name: nonnas-cookbook

volumes:
  postgres-data:
  redis-data:
  ollama-models:
  recipe-scans:

networks:
  public-net:
  backend-internal:
    internal: true          # not reachable from host
  data-net:
    internal: true          # not reachable from host

x-logging: &default-logging  # YAML anchor — reused by every long-running service
  driver: json-file
  options:
    max-size: "10m"
    max-file: "5"
```

---

### postgres

```yaml
postgres:
  image: pgvector/pgvector:${PGVECTOR_IMAGE_TAG:-0.7.0-pg17}
  restart: unless-stopped
  volumes:
    - postgres-data:/var/lib/postgresql/data
    - ./initdb:/docker-entrypoint-initdb.d:ro
  environment:
    POSTGRES_USER: ${POSTGRES_USER}
    POSTGRES_PASSWORD: ${POSTGRES_PASSWORD}
    POSTGRES_DB: ${POSTGRES_DB}
  networks:
    - data-net
  healthcheck:
    test: ["CMD-SHELL", "pg_isready -U ${POSTGRES_USER} -d ${POSTGRES_DB}"]
    interval: 5s
    timeout: 5s
    retries: 10
    start_period: 10s
  command: >
    postgres
    -c max_connections=100
    -c shared_buffers=256MB
  logging: *default-logging
  # deploy.resources.limits:  # uncomment: memory: 1g
```

---

### redis

```yaml
redis:
  image: redis:7-alpine
  restart: unless-stopped
  volumes:
    - redis-data:/data
    - ./redis/redis.conf:/usr/local/etc/redis/redis.conf:ro
  command: >
    redis-server /usr/local/etc/redis/redis.conf
    --requirepass "${REDIS_PASSWORD}"
  networks:
    - data-net
  healthcheck:
    test: ["CMD-SHELL", "redis-cli --no-auth-warning -a \"${REDIS_PASSWORD}\" ping | grep PONG"]
    interval: 5s
    timeout: 3s
    retries: 10
    start_period: 5s
  logging: *default-logging
  # deploy.resources.limits:  # uncomment: memory: 512m
```

---

### migrations (one-shot)

```yaml
migrations:
  image: ${BACKEND_API_IMAGE:-backend-api:dev}
  restart: "no"
  command: alembic -c /app/alembic.ini upgrade head
  depends_on:
    postgres:
      condition: service_healthy
  networks:
    - data-net
  env_file: .env
```

---

### backend-api (U1)

```yaml
backend-api:
  image: ${BACKEND_API_IMAGE:-backend-api:dev}
  restart: unless-stopped
  ports:
    - "8000:8000"           # public API
    # port 8001 (/internal/*) not exposed — accessible on backend-internal only
  depends_on:
    migrations:
      condition: service_completed_successfully
    redis:
      condition: service_healthy
  networks:
    - public-net
    - backend-internal
    - data-net
  env_file: .env
  volumes:
    - recipe-scans:/app/scans:rw
  healthcheck:
    test: ["CMD-SHELL", "curl -sf http://localhost:8000/health || exit 1"]
    interval: 10s
    timeout: 5s
    retries: 5
    start_period: 20s
  logging: *default-logging
  # deploy.resources.limits:  # uncomment: memory: 512m
```

---

### extraction-worker (U2)

```yaml
extraction-worker:
  image: ${EXTRACTION_WORKER_IMAGE:-extraction-worker:dev}
  restart: unless-stopped
  depends_on:
    backend-api:
      condition: service_healthy
    # ollama-init dependency added by docker-compose.with-ollama.yml (make up-full)
  networks:
    - backend-internal
    - data-net
  env_file: .env
  environment:
    MODEL_MODE: ${MODEL_MODE:-stub}
  volumes:
    - recipe-scans:/app/scans:ro
  healthcheck:
    test: ["CMD-SHELL", "pgrep -f 'python.*worker' || exit 1"]
    interval: 10s
    timeout: 3s
    retries: 3
    start_period: 15s
  logging: *default-logging
  # deploy.resources.limits:  # uncomment: memory: 2g
```

---

### meal-plan-worker (U3)

```yaml
meal-plan-worker:
  image: ${MEAL_PLAN_WORKER_IMAGE:-meal-plan-worker:dev}
  restart: unless-stopped
  depends_on:
    backend-api:
      condition: service_healthy
    # ollama-init dependency added by docker-compose.with-ollama.yml (make up-full)
  networks:
    - backend-internal
    - data-net
  env_file: .env
  environment:
    MODEL_MODE: ${MODEL_MODE:-stub}
  healthcheck:
    test: ["CMD-SHELL", "pgrep -f 'python.*worker' || exit 1"]
    interval: 10s
    timeout: 3s
    retries: 3
    start_period: 15s
  logging: *default-logging
  # deploy.resources.limits:  # uncomment: memory: 2g
```

---

### ollama  (profiles: [with-ollama])

```yaml
ollama:
  image: ollama/ollama:latest
  restart: unless-stopped
  profiles: [with-ollama]
  ports:
    - "127.0.0.1:11434:11434"   # explicit localhost binding; not in prod override
  volumes:
    - ollama-models:/root/.ollama
  networks:
    - data-net
  healthcheck:
    test: ["CMD-SHELL", "curl -sf http://localhost:11434/api/tags || exit 1"]
    interval: 15s
    timeout: 10s
    retries: 5
    start_period: 30s
  logging: *default-logging
  # GPU passthrough (NVIDIA only — uncomment when OLLAMA_GPU=true):
  # deploy:
  #   resources:
  #     reservations:
  #       devices:
  #         - driver: nvidia
  #           count: 1
  #           capabilities: [gpu]
  # deploy.resources.limits:  # uncomment: memory: 6g
```

---

### ollama-init  (profiles: [with-ollama])

```yaml
ollama-init:
  image: ollama/ollama:latest
  restart: "no"
  profiles: [with-ollama]
  entrypoint: ["/bin/bash", "/scripts/ollama-init.sh"]
  depends_on:
    ollama:
      condition: service_healthy
  volumes:
    - ollama-models:/root/.ollama
    - ./scripts/ollama-init.sh:/scripts/ollama-init.sh:ro
  networks:
    - data-net
  env_file: .env
```

---

## 2. `infra/docker-compose.with-ollama.yml` — Override for `make up-full`

Merged by `make up-full` only. Adds `ollama-init` dependency to workers so models are guaranteed available before any Ollama inference call.

```yaml
services:
  extraction-worker:
    depends_on:
      ollama-init:
        condition: service_completed_successfully

  meal-plan-worker:
    depends_on:
      ollama-init:
        condition: service_completed_successfully
```

---

## 3. `infra/redis/redis.conf`

```conf
# Persistence — RDB snapshots (Q3=A: noeviction, not allkeys-lru)
save 900 1
save 300 10
save 60 10000

# Memory cap
maxmemory 512mb
maxmemory-policy noeviction    # job queues must fail loudly, not drop entries silently

# NOTE: requirepass is NOT set here — Redis does not expand env vars in config
# files. Password is passed via the Compose command: field instead.
```

---

## 4. `infra/initdb/01-extensions.sql`

```sql
-- Runs automatically on first Postgres container start via /docker-entrypoint-initdb.d/
-- pgvector: needed by U1 (semantic search) and U3 (RAG retrieval via pgvector)
-- pg_trgm: needed by U1 for trigram full-text search (LIKE/ILIKE optimisation)
CREATE EXTENSION IF NOT EXISTS vector;
CREATE EXTENSION IF NOT EXISTS pg_trgm;

-- Index type guidance (actual index creation is U1's migration responsibility):
-- Use HNSW (not IVFFlat) for recipe embeddings:
--   CREATE INDEX ON recipes USING hnsw (embedding vector_cosine_ops);
-- HNSW has lower query latency and needs no training step for < 50k vectors.
```

---

~~## 5. `infra/initdb/02-healthuser.sql`~~ — **REMOVED**

`02-healthuser.sql` is not generated. The Compose health-check uses `pg_isready -U ${POSTGRES_USER}` (the superuser), so no separate role is needed. Shell variables like `${POSTGRES_DB}` inside `.sql` init files are not expanded by Postgres — the file would have failed with a literal `${POSTGRES_DB}` string. The file is dropped entirely; U1's Alembic migrations can create application roles as needed.

---

## 6. `infra/scripts/ollama-init.sh`

```bash
#!/usr/bin/env bash
# Pulls required Ollama models before U2/U3 start (called by ollama-init service).
# Reads model names from env vars; exits non-zero if any pull fails.
set -euo pipefail

OLLAMA_BASE_URL="${OLLAMA_HOST:-http://ollama:11434}"

pull_model() {
  local model="$1"
  echo "==> pulling model: ${model}"
  OLLAMA_HOST="${OLLAMA_BASE_URL}" ollama pull "${model}"
  echo "==> pulled: ${model}"
}

pull_model "${EXTRACTION_LLM_MODEL:-llama3:8b}"
pull_model "${PLAN_LLM_MODEL:-llama3:8b}"
pull_model "${EMBEDDING_MODEL:-nomic-embed-text}"

echo "==> all models ready"
```

---

## 7. `infra/scripts/backup.sh`

```bash
#!/usr/bin/env bash
# Manual backup: pg_dump + recipe scan volume tar.
# Usage: make backup  (invoked from repo root via Makefile)
# Output: infra/backups/backup-YYYYMMDD-HHMMSS/
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
INFRA_DIR="${SCRIPT_DIR}/.."

# Source infra/.env so POSTGRES_USER, POSTGRES_DB etc. are available.
# The script does not rely on the shell inheriting Compose env vars.
# shellcheck disable=SC1091
set -a
source "${INFRA_DIR}/.env"
set +a

TIMESTAMP="$(date +%Y%m%d-%H%M%S)"
BACKUP_DIR="${INFRA_DIR}/backups/backup-${TIMESTAMP}"
mkdir -p "${BACKUP_DIR}"

# Compose flags — must match Makefile so the right project/file is used.
COMPOSE="docker compose --project-directory ${INFRA_DIR} -f ${INFRA_DIR}/docker-compose.yml"

echo "==> backing up Postgres..."
${COMPOSE} exec -T postgres pg_dump \
  -U "${POSTGRES_USER}" \
  -d "${POSTGRES_DB}" \
  --format=custom \
  --file="/tmp/db-${TIMESTAMP}.dump"
${COMPOSE} cp "postgres:/tmp/db-${TIMESTAMP}.dump" "${BACKUP_DIR}/db.dump"

echo "==> backing up recipe scans volume..."
# Volume name = {compose-project-name}_{volume-name}.
# Project name is fixed to 'nonnas-cookbook' by the name: field in docker-compose.yml.
# If you rename the project, update this variable.
SCANS_VOLUME="nonnas-cookbook_recipe-scans"
docker run --rm \
  -v "${SCANS_VOLUME}:/source:ro" \
  -v "${BACKUP_DIR}:/backup" \
  alpine tar -czf /backup/recipe-scans.tar.gz -C /source .

echo "==> backup complete: ${BACKUP_DIR}"
echo "    files: db.dump, recipe-scans.tar.gz"
```

---

## 8. `infra/.env.example`

```dotenv
# ── Postgres ──────────────────────────────────────────────────────────────
POSTGRES_USER=nonna
POSTGRES_PASSWORD=CHANGE_ME_32_CHAR_RANDOM
POSTGRES_DB=nonnas_cookbook
PGVECTOR_IMAGE_TAG=0.7.0-pg17

# ── Redis ─────────────────────────────────────────────────────────────────
REDIS_PASSWORD=CHANGE_ME_32_CHAR_RANDOM
# Leave empty to disable Redis AUTH (development only):
# REDIS_PASSWORD=

# ── Application secrets ───────────────────────────────────────────────────
JWT_SECRET=CHANGE_ME_64_CHAR_RANDOM
INTERNAL_API_TOKEN=CHANGE_ME_64_CHAR_RANDOM

# ── AI models (Ollama) ────────────────────────────────────────────────────
EXTRACTION_LLM_MODEL=llama3:8b
PLAN_LLM_MODEL=llama3:8b
EMBEDDING_MODEL=nomic-embed-text

# ── Worker mode ───────────────────────────────────────────────────────────
# stub  = deterministic placeholder outputs (dev / CI)
# strict = real model inference; fails fast if artefacts missing
MODEL_MODE=stub

# ── GPU (optional) ────────────────────────────────────────────────────────
# Set to true and uncomment the GPU block in docker-compose.yml for NVIDIA GPU
OLLAMA_GPU=false

# ── Docker images ─────────────────────────────────────────────────────────
# Override to use pre-built registry images instead of local dev builds
# BACKEND_API_IMAGE=ghcr.io/yourname/nonnas-cookbook/backend-api:latest
# EXTRACTION_WORKER_IMAGE=ghcr.io/yourname/nonnas-cookbook/extraction-worker:latest
# MEAL_PLAN_WORKER_IMAGE=ghcr.io/yourname/nonnas-cookbook/meal-plan-worker:latest
```

---

## 9. Log Rotation — YAML Anchor Pattern (Q1=A)

The `x-logging` anchor defined at the top of `docker-compose.yml` is merged into every long-running service via `logging: *default-logging`. One-shot services (`migrations`, `ollama-init`) do not include the anchor — their logs are short-lived and not worth capping.

```yaml
# At top of docker-compose.yml:
x-logging: &default-logging
  driver: json-file
  options:
    max-size: "10m"
    max-file: "5"

# On each long-running service:
logging: *default-logging
```

This caps each service at ~50 MB of logs (5 × 10 MB files) with automatic rotation, requiring no Docker daemon configuration changes.

---

## 10. Backup Strategy (Q2=A)

`make backup` invokes `infra/scripts/backup.sh`. Output lands in `infra/backups/backup-YYYYMMDD-HHMMSS/`.

`infra/backups/` is gitignored. `README.md` recommends running `make backup` weekly and before any major schema migration.

Restore procedure (documented in `DEPLOY.md`). All commands run from the **repo root** using the same Compose flags as the Makefile. Container-side `$POSTGRES_USER` / `$POSTGRES_DB` expansion is used — the containers already have these vars injected from `env_file: .env` by Compose.

```bash
# --- Define the same COMPOSE shorthand used by the Makefile ---
COMPOSE="docker compose --project-directory infra -f infra/docker-compose.yml"

# --- Restore Postgres ---
# Step 1: copy the dump file into the running container
${COMPOSE} cp infra/backups/backup-YYYYMMDD/db.dump postgres:/tmp/db.dump

# Step 2: restore inside the container using its own env vars
${COMPOSE} exec postgres sh -c \
  'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean --if-exists /tmp/db.dump'

# Step 3: clean up the dump from the container
${COMPOSE} exec postgres rm /tmp/db.dump

# --- Restore scan images ---
# Volume name is stable: project name 'nonnas-cookbook' is fixed in docker-compose.yml
docker run --rm \
  -v nonnas-cookbook_recipe-scans:/target \
  -v "$(pwd)/infra/backups/backup-YYYYMMDD:/backup:ro" \
  alpine tar -xzf /backup/recipe-scans.tar.gz -C /target
```
