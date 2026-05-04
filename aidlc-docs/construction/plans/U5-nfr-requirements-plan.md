# U5 Infrastructure — NFR Requirements Plan

**Unit**: U5 Infrastructure (`infra/`)
**Stage**: NFR Requirements
**Functional Design**: Skipped — U5 has no business logic or domain models. All deliverables are infrastructure configuration.

**Context from units-of-work.md**: U5 owns Docker Compose orchestration, PostgreSQL + pgvector init, Redis config, Ollama config + model-pull, migration runner service, `.env` template, internal network isolation, health checks, and a Postgres backup script. It explicitly excludes Nginx config (owned by U4) and SQL schema migrations (owned by U1).

**Key prior decisions from Requirements Analysis**:
- Single contributor (Catherine), personal portfolio project, no production users yet
- "No third-party APIs" — AI inference via self-hosted Ollama
- Security extension fully enabled (SECURITY-01..15)
- PBT extension fully enabled — workers need a `MODEL_MODE=stub` path for CI

---

## Instructions

Please answer each question by filling in the letter choice after the `[Answer]:` tag. Choose X and add a description if none of the options fit.

---

## SECTION 1 — File Storage

### Question 1
How should recipe scan images be stored in the local development and CI environment?

The images are uploaded by the admin (Catherine), read by U2 during OCR, and served back to the frontend as signed or proxied URLs. An abstraction that resembles S3 makes future cloud migration trivial.

A) **Local Docker volume**, bind-mounted into U1 and U2 containers. Simple, zero overhead, fits a single-machine setup perfectly. A pre-commit script checks image paths stay inside the volume. *(Recommended for MVP — no external service, easy backup with `tar`.)*
B) **MinIO** (self-hosted S3-compatible store). Adds one more container but the S3 SDK works identically in local and production. U1 and U2 use `boto3`/`aiobotocore` against `http://minio:9000`.
C) Other (please describe after [Answer]: tag below)

[Answer]: A

---

## SECTION 2 — PostgreSQL + pgvector

### Question 2
Which base Docker image should U5 use for PostgreSQL?

pgvector must be installed to support U1's semantic search (C-04) and U3's RAG retrieval (C-18). Two common paths:

A) **`pgvector/pgvector:pg17`** (official pgvector image, Postgres 17 + pgvector pre-installed). Simplest init — just `CREATE EXTENSION IF NOT EXISTS vector;` in the init SQL. *(Recommended — latest stable, no manual extension install.)*
B) **`postgres:16`** with a custom `Dockerfile` that installs pgvector from source. Pins to Postgres 16 if any existing tooling requires it.
C) **`postgres:17`** with an init script that installs pgvector via `apt-get` at container startup. Works but adds ~30s to first startup.
X) Other (please describe after [Answer]: tag below)

[Answer]: A

---

## SECTION 3 — Redis

### Question 3
Which Redis persistence policy should U5 use?

U1 uses Redis as the job queue (extraction jobs, meal-plan jobs) and potentially for session caching. For a local dev / CI environment, data loss on restart is acceptable; for a production-like local environment, recovering the queue on restart is useful.

A) **No persistence (default, `--save ""`).** Queue items in memory only; restart loses queued jobs. Fine for dev/CI — workers retry at next startup. Simpler config. *(Recommended for MVP — no job state survives restart, but startup is instant and the queue fills quickly from U1.)*
B) **RDB snapshot (`save 900 1`)**. Redis snapshots every 15 min if at least 1 key changed. Queue survives most restarts. Adds a small overhead.
C) **AOF persistence (`appendonly yes`)**. Full write-ahead log; queue survives all restarts. Highest durability, largest disk footprint.
X) Other (please describe after [Answer]: tag below)

[Answer]: B

---

## SECTION 4 — Ollama Model Management

### Question 4
How should U5 manage which Ollama models are available at stack startup?

U2 needs an extraction LLM (Ollama-hosted, fine-tuned in U6) and an embedding model. U3 needs a meal-plan LLM. For local dev before U6 models are ready, a base model is needed as a stub.

A) **Init container that runs `ollama pull <model>` for each required model before U2/U3 start.** Model names read from environment variables (`EXTRACTION_LLM_MODEL`, `PLAN_LLM_MODEL`, `EMBEDDING_MODEL`). Sensible defaults (e.g. `llama3:8b`, `nomic-embed-text`) are used when envs are absent. *(Recommended — makes models explicit and version-pinnable without needing custom image layers.)*
B) **Bake model files into a custom Ollama Docker image** during a pre-build step. Stack startup is instant because models are in the image layer. Image is large (~4–8 GB per model). Requires a separate build pipeline.
C) **No init automation** — developer runs `docker exec ollama ollama pull <model>` manually. Simple but easy to forget, breaks clean deploys.
X) Other (please describe after [Answer]: tag below)

[Answer]: A

---

## SECTION 5 — Secrets Management

### Question 5
How should secrets (Postgres password, Redis password, JWT secret, internal API token, MinIO keys if used) be managed in the local development stack?

A) **`.env` file (gitignored) + `.env.example` template (committed).** `docker-compose.yml` uses `env_file: .env`. Developer copies `.env.example` to `.env` and fills in values. The internal API token is a long random string set in `.env`. *(Recommended for a single-contributor local project — simple and standard.)*
B) **Docker secrets (Swarm-style `secrets:` block).** More production-like but requires `docker stack deploy` rather than `docker compose up`. Overhead is high for a single-contributor laptop setup.
C) **Environment variables hard-coded in `docker-compose.yml`** (with obvious placeholder values). Easy to start but secrets end up committed; not recommended even for a portfolio project.
X) Other (please describe after [Answer]: tag below)

[Answer]: A

---

## SECTION 6 — Internal Network Security

### Question 6
How should U1's `/internal/*` endpoints (worker callbacks) be protected from public access in the local Docker Compose stack?

A) **Shared-secret header + internal-only Docker network.** U1, U2, U3 share a `backend-internal` Docker network; U1 is NOT directly reachable from the public network on the internal port. Workers authenticate with an `X-Internal-Token` header whose value comes from `.env`. *(Recommended — defence in depth: network isolation + token check.)*
B) **Internal token header only, no network segmentation.** All services on the same Compose network; only the token provides protection. Simpler but relies solely on secret management.
C) **mTLS between containers.** Strong but operationally complex for a local dev stack; better suited to a cloud deployment.
X) Other (please describe after [Answer]: tag below)

[Answer]: A

---

## SECTION 7 — Docker Compose Profiles

### Question 7
Should U5 define Docker Compose profiles to support different operating modes?

Use cases: (a) local dev (full stack), (b) CI (no Ollama pull, workers in stub mode), (c) full integration (real Ollama + real models for U6 testing).

A) **Three profiles: `dev` (default), `ci` (adds `MODEL_MODE=stub`, skips Ollama pull), `full` (adds Ollama + model pull, enables `MODEL_MODE=strict`).** Controlled via `--profile ci` flag or `COMPOSE_PROFILES` env var. *(Recommended — matches the CI/full distinction already established in U1..U3 deliverables.)*
B) **Two profiles: `default` (local dev with Ollama) and `ci` (stub mode).** Simpler; "full" testing merges with dev.
C) **No profiles** — a single `docker-compose.yml` with env vars toggling behaviour. Compose profiles aren't needed; `MODEL_MODE=stub` env var is sufficient.
X) Other (please describe after [Answer]: tag below)

[Answer]: A

---

## SECTION 8 — Migration Runner

### Question 8
How should the Alembic migration runner be wired into the Compose stack?

U1 owns the migration code; U5 owns the runner service config. Migrations must complete before U1 starts.

A) **Dedicated `migrations` service that runs `alembic upgrade head` and exits.** U1's service uses `depends_on: migrations: condition: service_completed_successfully`. *(Recommended — explicit dependency, restartable without running migrations again.)*
B) **Migration logic in U1's own entrypoint script** (`run_migrations.sh && start_server`). Simpler; no extra service. Downside: migrations re-run on every U1 container restart, which is slow.
C) **Init container pattern** (separate `init-migrations` container that runs before the full stack). Functionally identical to A but named differently.
X) Other (please describe after [Answer]: tag below)

[Answer]: A

---

## SECTION 9 — Container Resource Limits

### Question 9
Should U5 define `deploy.resources.limits` for containers in the Compose file?

For local dev, hard limits can cause unexpected OOM kills if the ML models are large. For CI, limits prevent runaway processes.

A) **Soft recommendations only via comments in `docker-compose.yml`** (e.g., `# recommended: mem_limit: 2g for U2`). Developer can uncomment for their hardware. No hard limits that break CI. *(Recommended for MVP — avoids OOM surprises on developer laptops with varying RAM.)*
B) **Hard resource limits on Ollama and the ML workers** (e.g., `mem_limit: 4g` for Ollama, `mem_limit: 2g` for U2/U3). Predictable but may fail on low-RAM machines.
C) **No resource configuration at all.** Docker defaults. Most permissive.
X) Other (please describe after [Answer]: tag below)

[Answer]: A

---

## SECTION 10 — Future Hosting Target

### Question 10
What is the anticipated future hosting path for this project once the MVP is complete?

This informs whether U5 should scaffold cloud-migration helpers (e.g., `docker-compose.prod.yml`, Fly.io TOML, Railway config) or stay purely local.

A) **Local-only for the foreseeable future.** The project is a private portfolio piece; no plan to host it publicly. U5 stays a pure local-dev stack with no cloud scaffolding. *(Choose if public hosting is not planned in the near term.)*
B) **Likely to deploy to a cheap cloud PaaS (Fly.io / Railway / Render) eventually.** U5 should include a `docker-compose.prod.yml` override + a `FLY.md` or `DEPLOY.md` placeholder even if the full production config isn't filled in yet.
C) **Likely to self-host on a VPS (DigitalOcean, Hetzner, etc.)** U5 should include a `docker-compose.prod.yml` with production overrides (no bind mounts, named volumes, external secrets) + Nginx reverse-proxy config at the VPS level.
X) Other (please describe after [Answer]: tag below)

[Answer]: B

---

## Next Steps

Once all answers are filled in, let me know. I will:
1. Validate answers for contradictions or ambiguities
2. Generate `aidlc-docs/construction/U5-infrastructure/nfr-requirements/nfr-requirements.md`
3. Generate `aidlc-docs/construction/U5-infrastructure/nfr-requirements/tech-stack-decisions.md`
4. Present the NFR Requirements completion message for your approval
