# NonnasCookbook — Local Dev Stack

Docker Compose infrastructure for local development. All commands run from the **repo root**.

## Prerequisites

- Docker Desktop (Mac/Windows) or Docker Engine + Compose v2 (Linux)
- Python 3.12 (for `make check-env`)
- GNU Make

## Quick start

```bash
# 1. Create your env file from the template
make env
# 2. Edit infra/.env — replace every CHANGE_ME value with a real random string
#    Tip: openssl rand -hex 32  generates a 32-byte random hex string
nano infra/.env

# 3. Validate the env file, then start the core stack
make up

# 4. Watch logs until migrations succeed and services are healthy
make logs
```

After a successful `make up` you should see:
- `migrations` exits with code 0 ("Finished running alembic upgrade head")
- `backend-api` passes its health check (`GET /health → 200`)
- `extraction-worker` and `meal-plan-worker` start in `MODEL_MODE=stub`

The API is now available at **http://localhost:8000**.

## Makefile targets

Run `make help` for the full list. Key targets:

| Target | Purpose |
|---|---|
| `make up` | Start core stack (no Ollama; stub AI mode) |
| `make up-full` | Start with Ollama + model pull (set `MODEL_MODE=strict` in `.env` for real AI) |
| `make up-limited` | Start with hard resource caps (see `docker-compose.limits.yml`) |
| `make down` | Stop stack; volumes preserved |
| `make logs` | Stream logs |
| `make backup` | Backup Postgres + scan images to `infra/backups/` |
| `make shell-db` | Open psql inside the postgres container |
| `make shell-redis` | Open redis-cli inside the redis container |
| `make reset` | **DANGER** — destroys all volumes |

## Using Ollama (full AI mode)

```bash
# 1. Edit infra/.env:
#    MODEL_MODE=strict
#    EXTRACTION_LLM_MODEL=<model name from U6>
#    PLAN_LLM_MODEL=<model name from U6>
# 2. Start with Ollama
make up-full
# Ollama pulls models on first run — may take several minutes.
# Workers start only after ollama-init completes successfully.
```

Ollama is accessible at **http://localhost:11434** (with-ollama profile only).

## Volumes

Named volumes persist across `make down`. Only `make reset` destroys them (with a confirmation prompt).

| Volume | Contents |
|---|---|
| `postgres-data` | Database |
| `redis-data` | Queue snapshots |
| `ollama-models` | Downloaded model files |
| `recipe-scans` | Uploaded scan images |

## Backup and restore

```bash
make backup   # creates infra/backups/backup-YYYYMMDD-HHMMSS/
```

See `DEPLOY.md` for restore commands.

## File layout

```
infra/
├── docker-compose.yml                  # core stack
├── docker-compose.with-ollama.yml      # merged by make up-full
├── docker-compose.prod.yml             # stub production override
├── docker-compose.limits.yml           # resource cap override
├── .env.example                        # template — commit this
├── .env                                # your secrets — gitignored
├── initdb/
│   └── 01-extensions.sql              # pgvector + pg_trgm
├── redis/
│   └── redis.conf                     # persistence, memory, eviction
├── scripts/
│   ├── ollama-init.sh                 # model pull for make up-full
│   └── backup.sh                      # invoked by make backup
├── backups/                            # gitignored output
├── DEPLOY.md                           # PaaS migration guide
└── README.md                           # this file
```
