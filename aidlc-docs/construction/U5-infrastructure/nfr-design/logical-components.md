# U5 Infrastructure — Logical Components

**Unit**: U5 Infrastructure (`infra/`)
**Approved**: 2026-05-03

---

## 1. Service Inventory

| Service name | Image | Profile | Type | Restart |
|---|---|---|---|---|
| `postgres` | `pgvector/pgvector:${PGVECTOR_IMAGE_TAG}` | (none — always) | Persistent DB | `unless-stopped` |
| `redis` | `redis:7-alpine` | (none — always) | Persistent queue/cache | `unless-stopped` |
| `migrations` | `backend-api:dev` (U1 image) | (none — always) | One-shot | `no` |
| `backend-api` | `backend-api:dev` | (none — always) | API service | `unless-stopped` |
| `extraction-worker` | `extraction-worker:dev` | (none — always) | Background worker | `unless-stopped` |
| `meal-plan-worker` | `meal-plan-worker:dev` | (none — always) | Background worker | `unless-stopped` |
| `ollama` | `ollama/ollama:latest` | `with-ollama` | AI inference | `unless-stopped` |
| `ollama-init` | `ollama/ollama:latest` | `with-ollama` | One-shot model pull | `no` |

---

## 2. Named Volumes

| Volume | Used by | Contents |
|---|---|---|
| `postgres-data` | `postgres` | Postgres data directory |
| `redis-data` | `redis` | RDB snapshot file |
| `ollama-models` | `ollama`, `ollama-init` | Downloaded model files |
| `recipe-scans` | `backend-api` (rw), `extraction-worker` (ro) | Uploaded scan images |

`docker compose down` does NOT remove named volumes. `docker compose down -v` removes them. The `Makefile` documents this distinction prominently.

---

## 3. Network Topology

```
HOST (ports exposed to developer)
  └─ :8000  ──────────────────────────►  public-net
  └─ :11434 (with-ollama profile only) ► ollama container

public-net
  ├── backend-api (port 8000)
  └── [frontend container, U4 — not managed by U5]

backend-internal
  ├── backend-api (port 8001 — /internal/* only)
  ├── extraction-worker
  └── meal-plan-worker

data-net
  ├── postgres          (port 5432)
  ├── redis             (port 6379)
  ├── ollama            (port 11434 — with-ollama profile)
  ├── backend-api
  ├── extraction-worker (read-only Postgres access)
  └── meal-plan-worker  (read-only Postgres + pgvector access)
```

**Access rules**:
- `extraction-worker` and `meal-plan-worker` have NO route to `public-net`. They cannot receive inbound HTTP.
- Workers reach U1's callback endpoints exclusively on `backend-internal` (`http://backend-api:8001/internal/...`).
- Postgres, Redis, and Ollama are NOT reachable from `public-net`. Only `backend-api` and the workers touch them.
- Ollama host port (`11434`) is bound to `127.0.0.1` only.

---

## 4. Startup Dependency Chain

### Base stack (default — no profile flag)

Workers start in `MODEL_MODE=stub` and never call Ollama. No Ollama dependency is needed.

```
postgres ──(healthy)──► migrations ──(completed_successfully)──► backend-api
                                                                  └── extraction-worker
                                                                  └── meal-plan-worker

redis ──(healthy)──► backend-api
```

Base `depends_on` in `docker-compose.yml`:

```yaml
migrations:
  depends_on:
    postgres:
      condition: service_healthy

backend-api:
  depends_on:
    migrations:
      condition: service_completed_successfully
    redis:
      condition: service_healthy

extraction-worker:
  depends_on:
    backend-api:
      condition: service_healthy
  # No depends_on: ollama-init here — added by the override file below.

meal-plan-worker:
  depends_on:
    backend-api:
      condition: service_healthy
  # No depends_on: ollama-init here — added by the override file below.

ollama-init:
  depends_on:
    ollama:
      condition: service_healthy
```

### With Ollama (`--profile with-ollama` + `docker-compose.with-ollama.yml`)

When `make up-full` is used, Compose merges `docker-compose.with-ollama.yml` into the base file. This override adds the `ollama-init` dependency to the workers, ensuring models are downloaded before workers begin processing any job that requires Ollama inference.

```
ollama ──(healthy)──► ollama-init ──(completed_successfully)──► extraction-worker
                                                                  └── meal-plan-worker
```

```yaml
# docker-compose.with-ollama.yml  (merged via: make up-full)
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

`make up-full` = `COMPOSE_PROFILES=with-ollama docker compose -f docker-compose.yml -f docker-compose.with-ollama.yml up`

**Why an override file rather than relying on Compose profile-exclusion logic**: Compose's behaviour when a `depends_on` target is excluded by a profile is not guaranteed consistent across versions — it can fail validation or silently ignore the dependency depending on the Compose release. An explicit override file is unambiguous: the dependency simply does not exist in the base file and is only introduced when the operator consciously merges the override.

---

## 5. Service Configuration Summary

### postgres
```yaml
image: pgvector/pgvector:${PGVECTOR_IMAGE_TAG}
restart: unless-stopped
volumes:
  - postgres-data:/var/lib/postgresql/data
  - ./initdb:/docker-entrypoint-initdb.d:ro
environment:
  POSTGRES_USER: ${POSTGRES_USER}
  POSTGRES_PASSWORD: ${POSTGRES_PASSWORD}
  POSTGRES_DB: ${POSTGRES_DB}
networks: [data-net]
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
# deploy.resources.limits:  # uncomment: memory: 1g
```

### redis
```yaml
image: redis:7-alpine
restart: unless-stopped
volumes:
  - redis-data:/data
  - ./redis/redis.conf:/usr/local/etc/redis/redis.conf:ro
command: redis-server /usr/local/etc/redis/redis.conf --requirepass "${REDIS_PASSWORD}"
networks: [data-net]
healthcheck:
  test: ["CMD-SHELL", "redis-cli --no-auth-warning -a \"${REDIS_PASSWORD}\" ping | grep PONG"]
  interval: 5s
  timeout: 3s
  retries: 10
  start_period: 5s
# deploy.resources.limits:  # uncomment: memory: 512m
```

### migrations
```yaml
image: backend-api:dev
restart: "no"
command: alembic -c /app/alembic.ini upgrade head
depends_on:
  postgres:
    condition: service_healthy
networks: [data-net]
env_file: .env
```

### backend-api (U1)
```yaml
image: backend-api:dev
restart: unless-stopped
ports:
  - "8000:8000"      # public API
depends_on:
  migrations:
    condition: service_completed_successfully
  redis:
    condition: service_healthy
networks: [public-net, backend-internal, data-net]
env_file: .env
healthcheck:
  test: ["CMD-SHELL", "curl -sf http://localhost:8000/health || exit 1"]
  interval: 10s
  timeout: 5s
  retries: 5
  start_period: 20s
# deploy.resources.limits:  # uncomment: memory: 512m
```

### extraction-worker (U2)
```yaml
image: extraction-worker:dev
restart: unless-stopped
depends_on:
  backend-api:
    condition: service_healthy
  # ollama-init dependency NOT declared here; added by docker-compose.with-ollama.yml
networks: [backend-internal, data-net]
env_file: .env
environment:
  MODEL_MODE: ${MODEL_MODE:-stub}
healthcheck:
  test: ["CMD-SHELL", "pgrep -f 'python.*worker' || exit 1"]
  interval: 10s
  timeout: 3s
  retries: 3
  start_period: 15s
# deploy.resources.limits:  # uncomment: memory: 2g
```

meal-plan-worker (U3) mirrors U2's configuration with its own image name.

### ollama  (profiles: [with-ollama])
```yaml
image: ollama/ollama:latest
restart: unless-stopped
profiles: [with-ollama]
ports:
  - "127.0.0.1:11434:11434"   # explicit localhost binding; not in prod override
volumes:
  - ollama-models:/root/.ollama
networks: [data-net]
healthcheck:
  test: ["CMD-SHELL", "curl -sf http://localhost:11434/api/tags || exit 1"]
  interval: 15s
  timeout: 10s
  retries: 5
  start_period: 30s
# GPU passthrough (NVIDIA only):
# deploy:
#   resources:
#     reservations:
#       devices:
#         - driver: nvidia
#           count: 1
#           capabilities: [gpu]
# deploy.resources.limits:  # uncomment: memory: 6g
```

### ollama-init  (profiles: [with-ollama])
```yaml
image: ollama/ollama:latest
restart: "no"
profiles: [with-ollama]
entrypoint: ["/bin/bash", "/scripts/ollama-init.sh"]
volumes:
  - ollama-models:/root/.ollama
  - ./scripts/ollama-init.sh:/scripts/ollama-init.sh:ro
depends_on:
  ollama:
    condition: service_healthy
networks: [data-net]
env_file: .env
```

---

## 6. Supporting Files

| File | Purpose |
|---|---|
| `infra/redis/redis.conf` | `save` policies, `maxmemory 512mb`, `maxmemory-policy noeviction`. No `requirepass` directive. |
| `infra/initdb/01-extensions.sql` | `CREATE EXTENSION IF NOT EXISTS vector; CREATE EXTENSION IF NOT EXISTS pg_trgm;` |
| `infra/initdb/02-healthuser.sql` | Read-only `health_check` role for the Postgres health-check command |
| `infra/scripts/ollama-init.sh` | Loop: `ollama pull ${EXTRACTION_LLM_MODEL}`, `ollama pull ${PLAN_LLM_MODEL}`, `ollama pull ${EMBEDDING_MODEL}`; exit non-zero on any failure |
| `infra/scripts/backup.sh` | `pg_dump` to timestamped file + `tar` of `recipe-scans` volume |
| `infra/.env.example` | Canonical list of all required env vars with `CHANGE_ME` placeholders |
| `infra/docker-compose.with-ollama.yml` | Override merged by `make up-full`: adds `depends_on: ollama-init` to workers |
| `infra/docker-compose.prod.yml` | Stub production override: remove `ports:` for Ollama, replace bind-mounts with named volumes, add resource limits |
| `infra/DEPLOY.md` | PaaS migration path, evaluation criteria for Fly.io / Railway / Render |
| `infra/README.md` | Local dev quickstart: copy `.env`, `make up`, links to Makefile targets |
| `Makefile` (monorepo root) | `up` = plain `docker compose up`; `up-full` = merges `docker-compose.with-ollama.yml` + `COMPOSE_PROFILES=with-ollama`; plus `down`, `build`, `test`, `env`, `check-env`, `backup`, `up-limited` |

---

## 7. Cross-Unit Obligations Created by U5 NFR Design

| ID | Obligation | Consumer unit |
|---|---|---|
| X-U5-01 | Workers must call `ml_artefacts.validate()` in their entrypoints before starting the main process when `MODEL_MODE=strict` | U2, U3 |
| X-U5-02 | U1 configures SQLAlchemy `pool_size=10`, `max_overflow=20` as starting defaults and documents tuning guidance | U1 |
| X-U5-03 | U1 must expose `GET /health` (no auth) returning 200 on the public port for the Compose health-check | U1 |
| X-U5-04 | U2/U3 must expose a process that matches `pgrep -f 'python.*worker'` (or equivalent) for the Compose health-check | U2, U3 |
| X-U5-05 | U1's queue-enqueue code must handle Redis `OOM command not allowed` errors explicitly (noeviction policy, loud failure) | U1 |

These obligations will be mirrored in U1/U2/U3 Functional Design when those units reach that stage.
