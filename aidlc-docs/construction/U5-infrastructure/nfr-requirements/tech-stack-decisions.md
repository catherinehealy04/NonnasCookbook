# U5 Infrastructure — Technology Stack Decisions

**Unit**: U5 Infrastructure (`infra/`)
**Approved**: 2026-05-03

---

## TS-U5-01 — Container Orchestration

| Attribute | Decision |
|---|---|
| Tool | Docker Compose v2 (`docker compose` CLI plugin) |
| Version | Latest stable (`2.x`); pinned in `.env.example` as `COMPOSE_VERSION` note |
| Entry point | `infra/docker-compose.yml` (single source of truth — no Compose file at repo root) |
| Profile mechanism | Core services unprofiled (always start); optional `with-ollama` profile for Ollama services only |

**Why Docker Compose**: Single-contributor laptop project; Compose is the industry standard for local multi-container development. Kubernetes overhead is unjustified.

**Rejected**: Docker Swarm (overkill for single-machine local dev), Kubernetes/Minikube (too much overhead for a portfolio project).

---

## TS-U5-02 — PostgreSQL

| Attribute | Decision |
|---|---|
| Image | `pgvector/pgvector:pg17` |
| Extension | pgvector (pre-installed in the chosen image) + `pg_trgm` (full-text trigram search) |
| Version pin | Via `.env.example` `PGVECTOR_IMAGE_TAG` var (e.g., `0.7.0-pg17`) |
| Init scripts | `infra/initdb/01-extensions.sql`, `infra/initdb/02-healthuser.sql` |
| Config tuning | `max_connections=100`, `shared_buffers=256MB` via `command:` |

**Why pgvector/pgvector:pg17**: Official image maintained by the pgvector project, Postgres 17 + pgvector pre-installed — no custom Dockerfile needed.

**Why HNSW over IVFFlat**: For the recipe collection size (< 50k vectors initially), HNSW delivers lower query latency with no training step. IVFFlat requires `VACUUM` + re-training when the table grows significantly.

**Rejected**: Managed Postgres services (not available locally without cost), Postgres 15 (pgvector HNSW was added in 0.5.0 / Postgres 15 minimum; using 17 gives latest performance improvements).

---

## TS-U5-03 — Redis

| Attribute | Decision |
|---|---|
| Image | `redis:7-alpine` |
| Config file | `infra/redis/redis.conf` (bind-mounted) |
| Persistence | RDB snapshot: `save 900 1`, `save 300 10`, `save 60 10000` |
| Data volume | `redis-data` named volume |
| Auth | `--requirepass "${REDIS_PASSWORD}"` passed via Compose `command:` (NOT in redis.conf — Redis does not expand env vars in config files) |
| Memory cap | `maxmemory 512mb`, `maxmemory-policy allkeys-lru` |

**Why RDB over no persistence**: Queue jobs survive Compose restarts (e.g., laptop close/open), avoiding duplicate job submissions from U1. The 15-minute RDB checkpoint window is acceptable — at most 15 min of queued work could be lost on crash, and U1 can re-enqueue manually.

**Why not AOF**: Full AOF write-ahead logging doubles disk writes for negligible benefit on a local dev queue of < 1000 jobs.

**Rejected**: Redis Cluster (single-machine, no need for horizontal scaling at MVP), Valkey (still maturing ecosystem for Python clients).

---

## TS-U5-04 — Ollama

| Attribute | Decision |
|---|---|
| Image | `ollama/ollama:latest` (updated via `docker compose pull`) |
| Model storage | `ollama-models` named volume |
| Model management | `ollama-init` init container runs `ollama pull` for each model var |
| Default stub models | `EXTRACTION_LLM_MODEL=llama3:8b`, `PLAN_LLM_MODEL=llama3:8b`, `EMBEDDING_MODEL=nomic-embed-text` |
| GPU | Optional, via `OLLAMA_GPU=true` in `.env` (NVIDIA only at MVP) |
| Profile | `profiles: [with-ollama]` — only starts when `COMPOSE_PROFILES=with-ollama` or `--profile with-ollama` |

**Why init container for model pull**: Keeps the stack reproducible on a fresh clone — no manual `docker exec` steps. Model names as env vars allow swapping to U6 fine-tuned artefacts without editing the Compose file.

**Why `nomic-embed-text`**: MIT-licensed, 768-dim embeddings, runs efficiently on CPU, well-supported in the Ollama model library.

**Rejected**: Baking models into image layers (image size 4–8 GB per model, slow CI image pulls, impractical for portfolio CI budget).

---

## TS-U5-05 — Secrets Management

| Attribute | Decision |
|---|---|
| Mechanism | `.env` file (gitignored) + `.env.example` (committed) |
| Load method | `env_file: infra/.env` in `docker-compose.yml` |
| Validation | `make check-env` target validates required vars before `up` |
| Anti-leak | gitleaks pre-commit + `infra/` in gitleaks scan scope |

**Why .env**: Industry-standard approach for single-contributor local projects. Docker Secrets requires Swarm mode and `docker stack deploy`, which is unnecessary overhead.

**Secrets inventory** (sourced from `.env`):

| Variable | Purpose | Min length |
|---|---|---|
| `POSTGRES_USER` | Postgres superuser | — |
| `POSTGRES_PASSWORD` | Postgres superuser password | 16 chars |
| `POSTGRES_DB` | Database name | — |
| `REDIS_PASSWORD` | Redis AUTH token | 16 chars |
| `JWT_SECRET` | U1 JWT signing key | 32 chars |
| `INTERNAL_API_TOKEN` | U1 `/internal/*` shared secret | 32 chars |
| `EXTRACTION_LLM_MODEL` | Ollama model name for U2 | — |
| `PLAN_LLM_MODEL` | Ollama model name for U3 | — |
| `EMBEDDING_MODEL` | Ollama embedding model name | — |
| `OLLAMA_GPU` | Enable GPU passthrough (`true`/`false`) | — |
| `PGVECTOR_IMAGE_TAG` | Postgres image version pin | — |
| `MODEL_MODE` | `stub` or `strict` for workers | — |

---

## TS-U5-06 — Network Topology

| Network | Services | Purpose |
|---|---|---|
| `public-net` | U1 (public port), U4 | Inbound HTTP from host |
| `backend-internal` | U1 (internal port), U2, U3 | Worker → U1 `/internal/*` callbacks |
| `data-net` | U1, U2 (read), U3 (read), Postgres, Redis, Ollama | Database + queue + AI service access |

U1 binds its public API port (`8000`) on `public-net` and its internal callback port (`8001`) on `backend-internal` only. Workers have no route to `public-net`.

---

## TS-U5-07 — Tooling

| Tool | Version | Purpose |
|---|---|---|
| Docker Compose | v2.x | Stack orchestration |
| Make | System default | Convenience targets (`up` = plain compose up; `up-full` = with-ollama profile; `down`, `build`, `test`, `env`, `check-env`, `backup`, `up-limited`) |
| Bash | 5.x | Init scripts, backup script, model-pull script |
| Python 3.12 | (from U0/U1 env) | `make check-env` validator if needed |

---

## TS-U5-08 — File Layout

```
infra/
├── docker-compose.yml          # main stack definition; core services unprofiled, optional with-ollama profile
├── docker-compose.prod.yml     # production override stub (TODO: fill for PaaS deploy)
├── .env.example                # committed template — all required vars with CHANGE_ME placeholders
├── initdb/
│   ├── 01-extensions.sql       # CREATE EXTENSION vector, pg_trgm
│   └── 02-healthuser.sql       # read-only health_check role
├── redis/
│   └── redis.conf              # RDB persistence, maxmemory; auth passed via Compose command
├── scripts/
│   ├── ollama-init.sh          # ollama pull loop (used by ollama-init service)
│   └── backup.sh               # pg_dump + scan volume tar (cron-friendly)
├── DEPLOY.md                   # PaaS migration guide stub
└── README.md                   # local dev quickstart (copy .env, make up)

# Monorepo root
Makefile                        # top-level convenience targets wrapping infra/
```
