# U2 Extraction Worker — Infrastructure Design

---

## 1. Compose Service Definition

Added to `infra/docker-compose.yml` alongside the existing service definitions from U5.

```yaml
extraction-worker:
  build:
    context: ..
    dockerfile: extraction-worker/Dockerfile
  image: extraction-worker:latest
  restart: unless-stopped
  networks:
    - backend-internal   # reaches U1 /internal/* endpoints
    - data-net           # reaches Postgres (read-only), Redis, Ollama
  depends_on:
    postgres:
      condition: service_healthy
    redis:
      condition: service_healthy
    migrations:
      condition: service_completed_successfully
  volumes:
    - scan-storage:/storage:ro                                          # scan files written by U1; read-only for U2
    - ${MODEL_ARTEFACTS_PATH:-./ml-training/models}:/artefacts:ro      # classifier artefacts from U6
  env_file:
    - .env
  environment:
    STORAGE_ROOT: /storage
    MODEL_ARTEFACTS_PATH: /artefacts
    OLLAMA_BASE_URL: http://ollama:11434
    U1_INTERNAL_BASE_URL: http://backend-api:8001
  healthcheck:
    test: ["CMD", "curl", "-sf", "http://localhost:${HEALTH_PORT:-8092}/health/ready"]
    interval: 30s
    timeout: 10s
    retries: 3
    start_period: 60s    # allows time for model loading in MODEL_MODE=strict
  logging:
    <<: *logging         # uses x-logging YAML anchor defined in U5's docker-compose.yml
```

**No host port mapping**: The health server (port 8092) is on the internal network only and is not mapped to the host. Docker's `healthcheck` command runs inside the container and reaches `localhost:8092` directly.

---

## 2. with-ollama Profile Override

Added to `infra/docker-compose.with-ollama.yml` (the existing file updated by U5):

```yaml
services:
  # extraction-worker is added here by U2 (not previously present in U5).
  # meal-plan-worker entries from U5 are preserved unchanged.
  extraction-worker:
    depends_on:
      ollama-init:
        condition: service_completed_successfully   # ensures models are pulled before worker starts
```

This overlay is activated with `make up-full` (which passes `-f docker-compose.yml -f docker-compose.with-ollama.yml`). In default `make up` (stub mode), the extraction-worker starts without Ollama entirely.

---

## 3. Resource Limits Override

Added to `infra/docker-compose.limits.yml` (the existing file updated by U5):

```yaml
services:
  extraction-worker:
    deploy:
      resources:
        limits:
          cpus: "4.0"
          memory: 4G
```

Activated with `make up-limited`.

---

## 4. Postgres Read-Only Role

**New file**: `infra/initdb/02-readonly-role.sh`

Use a shell init script instead of a plain `.sql` file so that `READER_PASSWORD` is expanded from the container's environment before the SQL is executed. Plain `.sql` files in the Postgres `docker-entrypoint-initdb.d/` directory are passed directly to `psql` with no variable substitution, so the `:'variable'` syntax requires the caller to pass `-v` flags — which the Docker entrypoint does not do automatically.

```bash
#!/usr/bin/env bash
set -euo pipefail

psql -v ON_ERROR_STOP=1 \
     --username "$POSTGRES_USER" \
     --dbname   "$POSTGRES_DB" \
  <<-EOSQL
    -- Read-only role for U2 Extraction Worker and U3 Meal Plan Worker.
    CREATE ROLE reader WITH LOGIN PASSWORD '${READER_PASSWORD:?READER_PASSWORD env var is not set}';
    GRANT CONNECT ON DATABASE nonnascookbook TO reader;
    GRANT USAGE ON SCHEMA public TO reader;
    GRANT SELECT ON ALL TABLES IN SCHEMA public TO reader;
    -- Covers future tables added by Alembic migrations:
    ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT SELECT ON TABLES TO reader;
EOSQL
```

Docker's Postgres entrypoint runs `.sh` files found in `docker-entrypoint-initdb.d/` as shell scripts, so `$READER_PASSWORD` is expanded normally from the environment. Add `READER_PASSWORD=CHANGE_ME` to `infra/.env.example` (see Section 6).

**Connection URL** (asyncpg direct, not SQLAlchemy):
```
DATABASE_URL_READONLY=postgresql://reader:CHANGE_ME@postgres:5432/nonnascookbook
```

---

## 5. Volume and Mount Summary

| Volume / Mount | Type | Host path / volume name | Container path | Access |
|---|---|---|---|---|
| `scan-storage` | Named volume (U5-owned) | `scan-storage` Docker volume | `/storage` | Read-only |
| Model artefacts | Bind mount (configurable) | `${MODEL_ARTEFACTS_PATH:-./ml-training/models}` | `/artefacts` | Read-only |

`scan-storage` is the same named volume that U1 writes scan files to. U2 mounts it read-only. No new named volumes are introduced by U2.

---

## 6. Environment Variables (`.env.example` additions)

Append to `infra/.env.example` under a `# U2 Extraction Worker` section:

```dotenv
# U2 Extraction Worker
DATABASE_URL_READONLY=postgresql://reader:CHANGE_ME@postgres:5432/nonnascookbook
READER_PASSWORD=CHANGE_ME
MODEL_ARTEFACTS_PATH=./ml-training/models
MODEL_MODE=stub
CLASSIFIER_VERSION=latest
EMBEDDING_MODEL=nomic-embed-text
OCR_TIMEOUT_SECONDS=60
LLM_TIMEOUT_SECONDS=90
EMBED_TIMEOUT_SECONDS=30
WORKER_CONCURRENCY=1
MAX_JOB_RETRIES=3
MAX_PDF_PAGES=10
AUTO_ACCEPT_THRESHOLD=0.85
CLASSIFIER_THRESHOLD=0.5
CIRCUIT_BREAKER_FAILURE_THRESHOLD=5
CIRCUIT_BREAKER_COOLDOWN_SECONDS=60
SHUTDOWN_TIMEOUT_SECONDS=300
HEALTH_PORT=8092
HEALTH_BIND=127.0.0.1   # localhost is correct: only the container's own healthcheck calls this; no other service needs to reach it
```

---

## 7. Network Access Summary

| Destination | Network | Purpose |
|---|---|---|
| `backend-api:8001` | `backend-internal` | POST to U1 `/internal/*` callback endpoints |
| `postgres:5432` | `data-net` | Read-only SQL queries (scan metadata, recipe status) |
| `redis:6379` | `data-net` | BLMOVE (extraction queue), LPUSH (DLQ), recovery lock |
| `ollama:11434` | `data-net` | LLM extraction and embedding HTTP calls (full mode only) |

The extraction-worker has no inbound connections from any network. It initiates all communication outbound.
