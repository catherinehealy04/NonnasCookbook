# U5 Infrastructure — NFR Requirements

**Unit**: U5 Infrastructure (`infra/`)
**Approved**: 2026-05-03
**Answers source**: U5-nfr-requirements-plan.md (Q1=A, Q2=A, Q3=B, Q4=A, Q5=A, Q6=A, Q7=A, Q8=A, Q9=A, Q10=B)

---

## 1. File Storage (Q1: A)

**Decision**: Local Docker named volume, bind-mounted read-write into U1 and read-only into U2.

**Requirements**:
- NFR-U5-STG-01: A single named volume `recipe-scans` holds all uploaded scan images. No external object-storage service in the MVP stack.
- NFR-U5-STG-02: U1 mounts the volume at `/app/scans` (read-write). U2 mounts it at `/app/scans` (read-only).
- NFR-U5-STG-03: The Postgres backup script (`infra/scripts/backup.sh`) must also back up this volume alongside the database dump.
- NFR-U5-STG-04: A comment block in `docker-compose.yml` documents the future S3 migration path (replace volume mount with `boto3` calls against a configurable `STORAGE_ENDPOINT` env var).

**Rationale**: Zero extra services; `tar` backups are trivial. An env-var abstraction on U1's storage client keeps cloud migration contained to one configuration change.

---

## 2. PostgreSQL + pgvector (Q2: A)

**Decision**: `pgvector/pgvector:pg17` — Postgres 17 + pgvector pre-installed.

**Requirements**:
- NFR-U5-PG-01: The Postgres container uses image `pgvector/pgvector:pg17`. Pin the full digest or minor version tag (e.g. `pgvector/pgvector:0.7.0-pg17`) in `.env` so upgrades are explicit.
- NFR-U5-PG-02: An init SQL script (`infra/initdb/01-extensions.sql`) runs `CREATE EXTENSION IF NOT EXISTS vector;` and `CREATE EXTENSION IF NOT EXISTS pg_trgm;` on first container start.
- NFR-U5-PG-03: A second init script (`infra/initdb/02-healthuser.sql`) creates a read-only `health_check` role used by the container health-check query (`SELECT 1`).
- NFR-U5-PG-04: `max_connections = 100`, `shared_buffers = 256MB` set via `command:` arguments in `docker-compose.yml`. Values are commented with "tune for your RAM" guidance.
- NFR-U5-PG-05: pgvector index type used by U3 RAG retrieval is HNSW (lower query latency than IVFFlat for < 1M vectors). Documented in a comment in `01-extensions.sql`; the actual index creation is U1's migration responsibility.

---

## 3. Redis (Q3: B)

**Decision**: RDB snapshot persistence (`save 900 1` — snapshot every 15 min if ≥ 1 key changed).

**Requirements**:
- NFR-U5-REDIS-01: Redis container uses `redis:7-alpine`. Config provided via `infra/redis/redis.conf` mounted at `/usr/local/etc/redis/redis.conf`.
- NFR-U5-REDIS-02: Persistence policy: `save 900 1` (15 min / 1 write), `save 300 10` (5 min / 10 writes), `save 60 10000` (60 s / 10000 writes). Balances durability vs overhead.
- NFR-U5-REDIS-03: RDB dump file stored in a named volume `redis-data`.
- NFR-U5-REDIS-04: Redis AUTH password passed via the Compose `command:` field — `redis-server /usr/local/etc/redis/redis.conf --requirepass "${REDIS_PASSWORD}"`. Docker Compose interpolates `${REDIS_PASSWORD}` from `env_file` before passing the command to the container, so the literal string `${REDIS_PASSWORD}` never reaches Redis. `redis.conf` itself does NOT contain a `requirepass` directive (Redis would not expand it). Empty `REDIS_PASSWORD` in `.env` disables auth.
- NFR-U5-REDIS-05: `maxmemory 512mb` and `maxmemory-policy allkeys-lru` set to prevent runaway memory growth on developer laptops.

**Rationale**: RDB persistence means queued jobs survive a Compose restart (e.g. laptop lid close), preventing duplicate work submissions. The overhead is negligible for a < 1k-job queue.

---

## 4. Ollama Model Management (Q4: A)

**Decision**: Init container that runs `ollama pull <model>` for each required model before U2/U3 start. Model names from environment variables.

**Requirements**:
- NFR-U5-OLLAMA-01: A dedicated `ollama-init` service (based on the same `ollama/ollama` image) runs `ollama pull` for `EXTRACTION_LLM_MODEL`, `PLAN_LLM_MODEL`, and `EMBEDDING_MODEL`. It exits with code 0 on success.
- NFR-U5-OLLAMA-02: U2 and U3 declare `depends_on: ollama-init: condition: service_completed_successfully` so workers never start before models are available.
- NFR-U5-OLLAMA-03: Default values in `.env.example`: `EXTRACTION_LLM_MODEL=llama3:8b`, `PLAN_LLM_MODEL=llama3:8b`, `EMBEDDING_MODEL=nomic-embed-text`. These are overridden with U6-trained model names once artefacts are ready.
- NFR-U5-OLLAMA-04: The `ollama` and `ollama-init` services declare `profiles: [with-ollama]`. They are only started when `COMPOSE_PROFILES=with-ollama` is set or `--profile with-ollama` is passed. When neither is set (default), Ollama is not started and `MODEL_MODE=stub` in `.env` makes workers use deterministic stub outputs.
- NFR-U5-OLLAMA-05: Model files are stored in a named volume `ollama-models` so `docker compose down` does not delete downloaded models (only `docker compose down -v` does).
- NFR-U5-OLLAMA-06: The `ollama-init` script logs each pull result. If any pull fails, the script exits non-zero, blocking U2/U3 startup.
- NFR-U5-OLLAMA-07: GPU passthrough: if `OLLAMA_GPU=true` is set in `.env`, the `ollama` service adds `deploy.resources.reservations.devices` for NVIDIA GPU. Defaults to CPU-only.

---

## 5. Secrets Management (Q5: A)

**Decision**: `.env` file (gitignored) + `.env.example` template (committed).

**Requirements**:
- NFR-U5-SEC-01: `infra/.env.example` is committed with clearly labelled placeholder values (e.g., `POSTGRES_PASSWORD=CHANGE_ME_32_CHAR_RANDOM`). It is the canonical list of all environment variables the stack requires.
- NFR-U5-SEC-02: `infra/.env` is gitignored globally. A `Makefile` target `make env` copies `.env.example` to `.env` and exits with a reminder to fill in values.
- NFR-U5-SEC-03: Required secrets: `POSTGRES_PASSWORD`, `POSTGRES_USER`, `POSTGRES_DB`, `REDIS_PASSWORD`, `JWT_SECRET` (≥ 32 chars), `INTERNAL_API_TOKEN` (≥ 32 chars), `PGVECTOR_IMAGE_TAG`, model name vars, `OLLAMA_GPU`.
- NFR-U5-SEC-04: `docker-compose.yml` uses `env_file: infra/.env` at the top level. No secrets are hard-coded in the Compose file.
- NFR-U5-SEC-05: A `Makefile` target `make check-env` validates that required vars are non-empty in `.env` before `docker compose up`. Fails fast with a human-readable error list.
- NFR-U5-SEC-06: gitleaks pre-commit hook (already configured in shared-contracts) is also configured at the monorepo root level so it scans the `infra/` directory and catches any accidental `.env` commits.

---

## 6. Internal Network Security (Q6: A)

**Decision**: Shared-secret header (`X-Internal-Token`) + isolated `backend-internal` Docker network.

**Requirements**:
- NFR-U5-NET-01: Three Docker networks defined in `docker-compose.yml`:
  - `public-net`: U1 ↔ reverse-proxy (or host port), U4 ↔ host port
  - `backend-internal`: U1 ↔ U2 ↔ U3 (workers call U1's `/internal/*` endpoints here)
  - `data-net`: U1 ↔ Postgres ↔ Redis; U2 ↔ Postgres (read-only); U3 ↔ Postgres (read-only)
- NFR-U5-NET-02: U1 does NOT expose its internal port (default `8001`) on `public-net`. Workers reach U1 only via `backend-internal` at `http://backend-api:8001/internal/...`.
- NFR-U5-NET-03: Every request to `/internal/*` carries `X-Internal-Token: ${INTERNAL_API_TOKEN}`. U1's internal-token middleware rejects requests with a missing or wrong token (401). Value sourced from `.env`.
- NFR-U5-NET-04: The Ollama service is on `data-net` only (U2/U3 reach it; U1 does not — U1 has no direct LLM calls).
- NFR-U5-NET-05: Health-check endpoints (`GET /health`) are on the public port and require no authentication (used by Docker health-check commands and future load balancers).

---

## 7. Docker Compose Profiles (Q7: revised)

**Decision**: One optional profile `with-ollama`; all core services are unprofiled (always start by default). `MODEL_MODE` in `.env` controls stub vs strict behaviour.

**Correction applied**: The original Q7=A wording defined a `dev` Compose profile as the "default," which is incorrect — services assigned to a named profile in Docker Compose do NOT start unless that profile is explicitly activated. Assigning core services to a `dev` profile would silently break `docker compose up`. The revised approach keeps core services unprofiled and uses the `with-ollama` profile only for the optional Ollama services.

**Requirements**:
- NFR-U5-PROF-01: All core services — Postgres, Redis, migrations, U1 backend-api, U2 extraction-worker, U3 meal-plan-worker — carry **no `profiles:` key**. They start with a plain `docker compose up`.
- NFR-U5-PROF-02: `ollama` and `ollama-init` services declare `profiles: [with-ollama]`. They only start when `COMPOSE_PROFILES=with-ollama` (env var) or `--profile with-ollama` (CLI) is set.
- NFR-U5-PROF-03: `MODEL_MODE` in `.env` (default: `stub`) controls worker behaviour. CI pipelines run `docker compose up` without `--profile with-ollama`; workers start in stub mode automatically. No separate `ci` profile is needed.
- NFR-U5-PROF-04: Full integration testing (real models) requires setting `COMPOSE_PROFILES=with-ollama` and `MODEL_MODE=strict` in `.env` (or inline: `COMPOSE_PROFILES=with-ollama MODEL_MODE=strict docker compose up`).
- NFR-U5-PROF-05: `Makefile` targets: `make up` = `docker compose up` (no Ollama, stub mode default); `make up-full` = `COMPOSE_PROFILES=with-ollama docker compose up` (Ollama + models; MODEL_MODE from `.env`).
- NFR-U5-PROF-06: The `migrations` service carries no profile and runs on every `docker compose up`.

---

## 8. Migration Runner (Q8: A)

**Decision**: Dedicated `migrations` service that runs `alembic upgrade head` and exits.

**Requirements**:
- NFR-U5-MIG-01: A `migrations` service in `docker-compose.yml` uses the same Docker image as U1 (`backend-api:dev`). Entrypoint: `alembic -c /app/alembic.ini upgrade head`.
- NFR-U5-MIG-02: U1 declares `depends_on: migrations: condition: service_completed_successfully`. U1 never starts if migrations fail.
- NFR-U5-MIG-03: `migrations` itself declares `depends_on: postgres: condition: service_healthy` so it never runs before Postgres is accepting connections.
- NFR-U5-MIG-04: Alembic config (`alembic.ini` and `env.py`) lives in U1's source tree. U5 only owns the Compose wiring.
- NFR-U5-MIG-05: If `alembic upgrade head` fails (non-zero exit), `docker compose up` surfaces the error and halts — the developer must inspect migration logs before retrying.

---

## 9. Container Resource Limits (Q9: A)

**Decision**: Soft recommendations via comments in `docker-compose.yml` only; no hard limits.

**Requirements**:
- NFR-U5-RES-01: Each service in `docker-compose.yml` includes a commented-out `deploy.resources.limits` block with recommended values:
  - Postgres: `memory: 1g`
  - Redis: `memory: 512m`
  - Ollama: `memory: 6g` (varies by model size)
  - U1: `memory: 512m`
  - U2: `memory: 2g`
  - U3: `memory: 2g`
- NFR-U5-RES-02: A `Makefile` target `make up-limited` uncomments and applies the resource limits (uses `docker compose --file ... --file docker-compose.limits.yml up`).
- NFR-U5-RES-03: Limits are deliberately opt-in to avoid OOM kills on developer laptops with 8 GB RAM when running the full stack.

---

## 10. Future Hosting Target (Q10: B)

**Decision**: Likely PaaS deployment (Fly.io / Railway / Render) in the future.

**Requirements**:
- NFR-U5-CLOUD-01: U5 includes a `infra/DEPLOY.md` document describing the intended PaaS migration path: what changes in Compose overrides, how managed Postgres/Redis replaces the container services, and how secrets move to platform env vars.
- NFR-U5-CLOUD-02: U5 includes a `infra/docker-compose.prod.yml` override file (initially a stub with `TODO` sections) that replaces bind mounts with named volumes, removes dev-only init containers, and sets production-appropriate resource limits.
- NFR-U5-CLOUD-03: No Fly.io / Railway TOML is committed at this stage (platform choice is not final). `DEPLOY.md` documents the evaluation criteria (cost, GPU availability for Ollama, free tier).
- NFR-U5-CLOUD-04: The monorepo `Makefile` includes a `make build-images` target that tags and pushes all service images to a container registry (placeholder — registry URL from env var).

---

## Security Extension Compliance Summary

| SECURITY rule | Applicable | Status |
|---|---|---|
| SECURITY-01 (no secrets in code) | Yes | NFR-U5-SEC-01..06 enforce .env only, gitignore, gitleaks |
| SECURITY-02 (network isolation) | Yes | NFR-U5-NET-01..05 define three-network topology |
| SECURITY-03 (internal-service auth) | Yes | NFR-U5-NET-03 X-Internal-Token header requirement |
| SECURITY-04 (security headers) | N/A | Nginx security headers owned by U4 |
| SECURITY-05..15 (application-layer) | N/A | Enforced by U1..U4; U5 is infra config only |

## PBT Extension Compliance Summary

| Rule | Applicable | Status |
|---|---|---|
| PBT (property-based tests) | N/A | U5 has no application code; no PBT targets |
| MODEL_MODE=stub for CI | Yes | NFR-U5-PROF-03 — default `.env` value is `stub`; no CI profile needed |
