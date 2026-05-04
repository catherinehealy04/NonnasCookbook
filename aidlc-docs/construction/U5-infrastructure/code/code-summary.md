# U5 Infrastructure — Code Summary

Generated at: Code Generation Part 2 completion, 2026-05-04.

## Application files (`infra/` and repo root)

| File | Description |
|---|---|
| `infra/docker-compose.yml` | Core Compose stack: 8 services, 3 networks, 4 volumes, x-logging YAML anchor, health checks, restart policies |
| `infra/docker-compose.with-ollama.yml` | Override merged by `make up-full`: adds `ollama-init` dependency to U2/U3 workers |
| `infra/docker-compose.prod.yml` | Stub production override: removes Ollama host port, applies resource limits, documents PaaS service replacements |
| `infra/docker-compose.limits.yml` | Resource-cap override for `make up-limited`: hard memory limits per service |
| `infra/redis/redis.conf` | RDB persistence (save 900/300/60), `maxmemory 512mb`, `noeviction` policy; no `requirepass` (passed via Compose `command:`) |
| `infra/initdb/01-extensions.sql` | Postgres init: `CREATE EXTENSION vector` + `pg_trgm`; HNSW index guidance comment |
| `infra/scripts/ollama-init.sh` | Pulls `EXTRACTION_LLM_MODEL`, `PLAN_LLM_MODEL`, `EMBEDDING_MODEL` from env; exits non-zero on failure |
| `infra/scripts/backup.sh` | Sources `infra/.env`; `pg_dump` + scan volume `tar`; outputs to `infra/backups/backup-YYYYMMDD-HHMMSS/` |
| `infra/.env.example` | Committed env template: 13 required vars with `CHANGE_ME` placeholders |
| `infra/.gitignore` | Gitignores `infra/.env` and `infra/backups/` |
| `infra/README.md` | Local dev quickstart: prerequisites, `make env`, `make up`, Makefile reference, volume/backup notes |
| `infra/DEPLOY.md` | PaaS migration stub: local→PaaS service mapping, Fly.io/Railway/Render evaluation criteria, restore procedure |
| `Makefile` (repo root) | `COMPOSE` variable + 12 targets: `up`, `up-full`, `up-limited`, `down`, `logs`, `ps`, `build`, `env`, `check-env`, `backup`, `shell-db`, `shell-redis`; `check-env` validates `infra/.env` before any stack start |

## Key design decisions recorded in code

| Decision | Where |
|---|---|
| `noeviction` Redis policy | `redis.conf` |
| `requirepass` via `command:` not `redis.conf` | `docker-compose.yml` redis service |
| `127.0.0.1:11434:11434` explicit Ollama binding | `docker-compose.yml` ollama service |
| `ollama-init` dependency NOT in base file | `docker-compose.with-ollama.yml` |
| `.env` sourced at top of `backup.sh` | `scripts/backup.sh` |
| Volume name `nonnas-cookbook_recipe-scans` documented | `scripts/backup.sh` comment |
| Container-side env expansion for `shell-db`/`shell-redis` | `Makefile` shell targets |
| `check-env` blocks `make up` on missing/CHANGE_ME vars | `Makefile` check-env target |

## Cross-unit obligations created (X-U5-01..05)

These are documented in `logical-components.md` and must be mirrored in U1/U2/U3 Functional Design:

| ID | Obligation | Consumer |
|---|---|---|
| X-U5-01 | Workers call `ml_artefacts.validate()` at startup when `MODEL_MODE=strict` | U2, U3 |
| X-U5-02 | U1 configures SQLAlchemy `pool_size=10`, `max_overflow=20` | U1 |
| X-U5-03 | U1 exposes `GET /health` (no auth) on public port | U1 |
| X-U5-04 | U2/U3 expose a process matching `pgrep -f 'python.*worker'` | U2, U3 |
| X-U5-05 | U1 queue-enqueue code handles Redis `OOM command not allowed` explicitly | U1 |
