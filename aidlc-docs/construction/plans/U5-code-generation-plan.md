# U5 Infrastructure — Code Generation Plan

**Unit**: U5 Infrastructure (`infra/`)
**Workspace root**: `/Users/catherinehealy/Documents/NonnasCookbook/NonnasCookbook/`
**Application code path**: `infra/` and `Makefile` (workspace root)
**Documentation path**: `aidlc-docs/construction/U5-infrastructure/code/` (markdown summaries only)

All design decisions are resolved in the Infrastructure Design artifacts. This plan translates those specifications directly into files — no further design choices needed.

---

## Generation Sequence

### Phase A — Core Compose stack

- [x] **Step 1** — `infra/docker-compose.yml`
  - Full Compose spec per Section 1 of infrastructure-design.md
  - Includes: named volumes, three networks, `x-logging` YAML anchor, all 8 service definitions (postgres, redis, migrations, backend-api, extraction-worker, meal-plan-worker, ollama, ollama-init) with health checks, restart policies, network assignments, logging, and commented resource limit blocks.

- [x] **Step 2** — `infra/docker-compose.with-ollama.yml`
  - Override file per Section 2 of infrastructure-design.md
  - Adds `depends_on: ollama-init: condition: service_completed_successfully` to extraction-worker and meal-plan-worker.

- [x] **Step 3** — `infra/docker-compose.prod.yml`
  - Stub production override (TODO sections) per NFR-U5-CLOUD-02.
  - Removes `ports:` for Ollama, switches bind-mounts to named volumes, documents PaaS overrides.

- [x] **Step 4** — `infra/docker-compose.limits.yml`
  - Resource-limit override file for `make up-limited` per NFR-U5-RES-02.
  - Provides hard `deploy.resources.limits` for all long-running services.

---

### Phase B — Service configuration files

- [x] **Step 5** — `infra/redis/redis.conf`
  - RDB persistence policy, `maxmemory noeviction`, no `requirepass` (per DP-U5-REDIS-02).

- [x] **Step 6** — `infra/initdb/01-extensions.sql`
  - `CREATE EXTENSION IF NOT EXISTS vector; CREATE EXTENSION IF NOT EXISTS pg_trgm;`
  - HNSW guidance comment.

---

### Phase C — Scripts

- [x] **Step 7** — `infra/scripts/ollama-init.sh`
  - Pulls `EXTRACTION_LLM_MODEL`, `PLAN_LLM_MODEL`, `EMBEDDING_MODEL` from env; exits non-zero on failure.

- [x] **Step 8** — `infra/scripts/backup.sh`
  - Sources `infra/.env`; uses `COMPOSE` variable; pg_dump + scan volume tar per Section 7 of infrastructure-design.md.

---

### Phase D — Environment and secrets

- [x] **Step 9** — `infra/.env.example`
  - All 13 required env vars with `CHANGE_ME` placeholders per Section 8 of infrastructure-design.md.

- [x] **Step 10** — `infra/.gitignore`
  - Ignores `infra/.env` and `infra/backups/`.

---

### Phase E — Makefile and tooling

- [x] **Step 11** — `Makefile` (monorepo root)
  - `COMPOSE` variable; all targets per Section 5 of deployment-architecture.md (`up`, `up-full`, `up-limited`, `down`, `logs`, `ps`, `build`, `env`, `check-env`, `backup`, `shell-db`, `shell-redis`).
  - `check-env` target: validates required vars are non-empty in `infra/.env`.
  - `make reset` target (with a confirmation prompt / warning comment).

---

### Phase F — Documentation

- [x] **Step 12** — `infra/README.md`
  - Local dev quickstart: prerequisites, `make env`, edit `.env`, `make up`, links to all Makefile targets, Ollama note, `make up-full` instructions.

- [x] **Step 13** — `infra/DEPLOY.md`
  - PaaS migration guide stub per NFR-U5-CLOUD-01 and deployment-architecture.md Section 8.

---

### Phase G — Code summary

- [x] **Step 14** — `aidlc-docs/construction/U5-infrastructure/code/code-summary.md`
  - File inventory with one-line description per file.

---

## File Inventory (14 steps → 14 files)

| Step | File | Location |
|---|---|---|
| 1 | `docker-compose.yml` | `infra/` |
| 2 | `docker-compose.with-ollama.yml` | `infra/` |
| 3 | `docker-compose.prod.yml` | `infra/` |
| 4 | `docker-compose.limits.yml` | `infra/` |
| 5 | `redis.conf` | `infra/redis/` |
| 6 | `01-extensions.sql` | `infra/initdb/` |
| 7 | `ollama-init.sh` | `infra/scripts/` |
| 8 | `backup.sh` | `infra/scripts/` |
| 9 | `.env.example` | `infra/` |
| 10 | `.gitignore` | `infra/` |
| 11 | `Makefile` | repo root |
| 12 | `README.md` | `infra/` |
| 13 | `DEPLOY.md` | `infra/` |
| 14 | `code-summary.md` | `aidlc-docs/construction/U5-infrastructure/code/` |

---

## Approval gate

After approval, Part 2 executes the steps in order, marking each `[x]` immediately after the step's file is written.
