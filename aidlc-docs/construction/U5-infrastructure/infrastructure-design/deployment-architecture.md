# U5 Infrastructure — Deployment Architecture

**Unit**: U5 Infrastructure (`infra/`)
**Approved**: 2026-05-04

---

## 1. Environment Overview

| Environment | How to start | Ollama | MODEL_MODE | Notes |
|---|---|---|---|---|
| **Default dev** | `make up` | Not started | `stub` (default in `.env.example`) | Fast startup; workers use placeholder AI outputs |
| **Full dev** | `make up-full` | Started + models pulled | Must set `MODEL_MODE=strict` in `infra/.env` | Ollama runs but workers still use stubs until `MODEL_MODE=strict` is explicitly set |
| **CI** | `make up` (or equivalent `COMPOSE` invocation) | Not started | `stub` | Identical to default dev; CI pipeline runs the same Makefile target |
| **Limited dev** | `make up-limited` | Not started | `stub` | Hard resource caps enabled via `docker-compose.limits.yml` override |

---

## 2. Container Network Diagram

```
DEVELOPER MACHINE
│
├── localhost:8000  ─────────────────────────────────┐
│                                                      ▼
│                                              ┌─────────────┐
│                                              │ backend-api │  public-net
│                                              │  (port 8000)│◄── browser / U4 frontend
│                                              └──────┬──────┘
│                                                     │
│                          ┌──────────────────────────┤ backend-internal
│                          │                          │ (internal=true, no host access)
│                          ▼                          ▼
│                  ┌──────────────┐         ┌──────────────────┐
│                  │  extraction  │         │  meal-plan       │
│                  │  worker (U2) │         │  worker (U3)     │
│                  └──────┬───────┘         └────────┬─────────┘
│                         │                          │
│          ┌──────────────▼──────────────────────────▼──────────────────┐
│          │                       data-net                              │
│          │  (internal=true, not reachable from host)                   │
│          │                                                             │
│          │  ┌──────────┐  ┌───────┐  ┌──────────────────────────┐    │
│          │  │ postgres │  │ redis │  │ ollama (with-ollama only) │    │
│          │  │ :5432    │  │ :6379 │  │ :11434                   │    │
│          │  └──────────┘  └───────┘  └──────────────────────────┘    │
│          └─────────────────────────────────────────────────────────────┘
│
└── localhost:11434 ──► ollama (with-ollama profile only; 127.0.0.1 binding)
```

**Key access rules**:
- Workers (`extraction-worker`, `meal-plan-worker`) have **no** route to `public-net` — they cannot receive inbound HTTP connections
- Workers reach U1's `/internal/*` callbacks exclusively via `backend-internal` at `http://backend-api:8001`
- Postgres, Redis, Ollama are reachable only from within `data-net` — no host port exposure (except Ollama debug port when `with-ollama` profile is active)

---

## 3. Startup Sequence

### Default dev (`make up`)

```
Step 1:  postgres starts → health-check passes (~10s)
Step 2:  redis starts    → health-check passes (~5s)
         [both run in parallel]

Step 3:  migrations runs → alembic upgrade head → exits 0

Step 4:  backend-api starts → health-check passes (~20s)

Step 5:  extraction-worker starts (MODEL_MODE=stub)
         meal-plan-worker starts   (MODEL_MODE=stub)
         [both run in parallel]
```

### Full dev (`make up-full`)

All of the above, plus:

```
Step 1a: ollama starts    → health-check passes (~30s, first model load)
Step 1b: ollama-init runs → pulls EXTRACTION_LLM_MODEL, PLAN_LLM_MODEL,
                            EMBEDDING_MODEL → exits 0

[Steps 2–4 same as above]

Step 5:  extraction-worker starts — waits for ollama-init completed_successfully
         meal-plan-worker starts   — waits for ollama-init completed_successfully
```

---

## 4. Volume Strategy

| Volume | Lifecycle | Data loss on `docker compose down` | Data loss on `docker compose down -v` |
|---|---|---|---|
| `postgres-data` | Permanent | No | Yes |
| `redis-data` | Permanent | No | Yes |
| `ollama-models` | Permanent | No | Yes (re-pull needed) |
| `recipe-scans` | Permanent | No | Yes |

`make down` stops the stack and preserves all volumes.
`make reset` (documented in README; not wired by default until Code Generation) destroys all volumes — complete reset. Use with caution.

---

## 5. Makefile Target Reference

The Makefile at the repo root defines a `COMPOSE` variable so all targets use the correct project directory and file path:

```makefile
# infra/ is the project root; all relative paths in docker-compose.yml resolve from there
COMPOSE := docker compose --project-directory infra -f infra/docker-compose.yml
```

| Target | Expands to | Purpose |
|---|---|---|
| `make up` | `$(COMPOSE) up -d` | Start core stack (no Ollama; `MODEL_MODE=stub` default) |
| `make up-full` | `COMPOSE_PROFILES=with-ollama $(COMPOSE) -f infra/docker-compose.with-ollama.yml up -d` | Full stack with Ollama; set `MODEL_MODE=strict` in `infra/.env` for real AI inference |
| `make up-limited` | `$(COMPOSE) -f infra/docker-compose.limits.yml up -d` | Start with hard resource caps |
| `make down` | `$(COMPOSE) down` | Stop stack, preserve volumes |
| `make logs` | `$(COMPOSE) logs -f` | Stream all logs |
| `make ps` | `$(COMPOSE) ps` | Show service status |
| `make build` | `$(COMPOSE) build` | Build local service images |
| `make env` | `cp infra/.env.example infra/.env` | Create `.env` from template |
| `make check-env` | Python/bash validator | Assert all required vars are non-empty in `infra/.env` |
| `make backup` | `bash infra/scripts/backup.sh` | pg_dump + scan volume tar (sources `infra/.env` internally) |
| `make shell-db` | `$(COMPOSE) exec postgres sh -lc 'psql -U "$$POSTGRES_USER" -d "$$POSTGRES_DB"'` | Open Postgres shell (vars expanded by the container's own env, not the Makefile's shell) |
| `make shell-redis` | `$(COMPOSE) exec redis sh -lc 'redis-cli --no-auth-warning -a "$$REDIS_PASSWORD"'` | Open Redis CLI (same container-side expansion) |

---

## 6. Operational Runbook

### First-time setup

```bash
cd NonnasCookbook          # repo root — all make targets run from here
make env                   # copies infra/.env.example → infra/.env
# Edit infra/.env: replace every CHANGE_ME value with a real random string
make check-env             # validates required vars before starting
make up                    # starts core stack
make logs                  # watch logs; confirm "migrations exited with code 0"
```

### Day-to-day development

```bash
make up      # start (or resume) the stack
make logs    # watch logs
make down    # stop when done; volumes are preserved
```

### Full AI integration test (requires U6 artefacts)

```bash
# 1. Edit infra/.env: set MODEL_MODE=strict and point model vars to U6 artefact names
# 2. Start full stack (Ollama pulls models, workers wait for ollama-init to complete)
make up-full
```

### Rebuilding a service image

```bash
make build                 # rebuilds all local images
# or rebuild one:
docker compose --project-directory infra -f infra/docker-compose.yml build backend-api
make down && make up       # restart with new image
```

### Running migrations manually

```bash
docker compose --project-directory infra -f infra/docker-compose.yml \
  run --rm migrations alembic upgrade head
# specific revision:
docker compose --project-directory infra -f infra/docker-compose.yml \
  run --rm migrations alembic upgrade <rev>
```

### Checking Redis queue

```bash
make shell-redis
> LLEN extraction_jobs        # queue depth
> LRANGE extraction_jobs 0 4  # peek at first 5 items
```

### Emergency: reset everything

```bash
make backup   # run FIRST if you care about the data
make down
docker compose --project-directory infra -f infra/docker-compose.yml down -v
# ↑ destroys ALL volumes — DATA LOSS; only use for a clean-slate reset
```

---

## 7. Security Checklist

| Item | Enforced by |
|---|---|
| No secrets in source code | `.env` gitignored; gitleaks pre-commit |
| `backend-internal` not reachable from host | `internal: true` on the Docker network |
| `/internal/*` protected by shared-secret header | `X-Internal-Token` middleware in U1 |
| Redis AUTH password never in config file | `--requirepass` via Compose `command:` interpolation |
| Ollama localhost binding explicit | `127.0.0.1:11434:11434` |
| Log cap prevents disk exhaustion | `x-logging` YAML anchor on all long-running services |
| `make check-env` blocks startup with missing secrets | Validates before `docker compose up` |

---

## 8. Future Production Migration Notes (PaaS)

See `infra/DEPLOY.md` (generated in Code Generation) for the full PaaS migration guide stub. Key changes for a PaaS deployment:

| Local (Compose) | PaaS replacement |
|---|---|
| `pgvector/pgvector:pg17` container | Managed Postgres + pgvector extension (Supabase, Neon, Railway Postgres) |
| `redis:7-alpine` container | Managed Redis (Railway, Upstash) |
| `ollama` container | Fly.io GPU machine or local Ollama sidecar |
| `recipe-scans` named volume | S3-compatible object storage (Fly.io Tigris, Cloudflare R2) |
| `.env` file | Platform env var dashboard |
| `make backup` | Managed DB backup + object storage versioning |
