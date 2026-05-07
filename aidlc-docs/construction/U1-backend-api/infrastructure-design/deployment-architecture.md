# U1 Backend API — Deployment Architecture

This document describes how U1 fits into the overall deployment, the developer workflow, and the operational runbook for the backend API service.

---

## 1. Build and Image Lifecycle

```
repo root/
├── backend-api/          ← U1 source
│   ├── Dockerfile        ← multi-stage build
│   ├── pyproject.toml
│   ├── uv.lock           ← committed; never manually edited
│   ├── alembic.ini
│   ├── alembic/
│   └── backend_api/
├── shared-contracts/     ← U0 (included in build context)
└── infra/
    ├── docker-compose.yml
    ├── docker-compose.dev.yml    ← hot-reload dev override
    └── Makefile
```

### Build command

```
make build-backend-api
```

Runs from the repo root (build context = repo root) so the Dockerfile can reach `shared-contracts/`:

```
docker build -f backend-api/Dockerfile -t backend-api:dev .
```

The migrations service in Compose uses the same image tag (`backend-api:dev`), so a single build covers both.

---

## 2. Environment Summary

| Environment | How to start | Backend reload | Model mode | Notes |
|---|---|---|---|---|
| **Dev (default)** | `make dev` | ✅ Hot reload via dev overlay | stub | Mounts source; no Ollama |
| **Dev (standard, no reload)** | `make up` | ❌ | stub | Same as prod image config |
| **Full (with Ollama)** | `make up-full` + `MODEL_MODE=strict` | ❌ | strict | Requires `MODEL_MODE=strict` in `.env` |
| **CI** | `uv run pytest ...` | N/A | N/A | testcontainers provision DB + Redis |

---

## 3. Startup Sequence

```
make up (or make dev)
    │
    ▼
postgres         — starts, healthcheck passes (pg_isready)
redis            — starts, healthcheck passes (redis-cli ping)
    │
    ▼
migrations       — runs `alembic upgrade head` (once; exits 0)
                   creates schema + FTS trigger + all indexes
    │
    ▼
backend-api      — starts uvicorn; healthcheck probes /health/ready
                   waits until postgres + redis both respond
    │
    ▼
extraction-worker
meal-plan-worker — start after backend-api is healthy
```

On first run, `migrations` creates the full schema including the `update_recipe_search_vector` trigger function and the `idx_recipes_search_vector` GIN index.

---

## 4. Developer Workflow

### First-time setup

```bash
# 1. Copy env file
cp infra/.env.example infra/.env
# 2. Fill in CHANGE_ME values (JWT_SECRET_KEY, INTERNAL_TOKEN, POSTGRES_PASSWORD, etc.)

# 3. Build the backend-api image
make build-backend-api

# 4. Start the full stack (no Ollama)
make up

# 5. Verify
curl http://localhost:8000/health/ready
# → {"status": "ready", "db": "ok", "redis": "ok"}
```

### Daily dev with hot reload

```bash
make dev
# backend-api mounts ../backend-api/backend_api into the container
# Uvicorn watches /app/backend_api for changes
# Edit → save → Uvicorn reloads within ~1s
```

### Running tests locally (outside Docker)

```bash
cd backend-api
uv sync           # install all deps including dev group

# Fast unit tests (no DB)
uv run pytest backend_api/tests/unit/ -v

# Integration tests (spins up testcontainers automatically)
uv run pytest backend_api/tests/integration/ -v

# With benchmarks
uv run pytest backend_api/tests/integration/test_perf/ -v --benchmark-warmup=on
```

### Adding a new dependency

```bash
cd backend-api
uv add <package>      # adds to pyproject.toml and regenerates uv.lock
uv audit              # verify no known vulnerabilities introduced
# Commit both pyproject.toml and uv.lock
make build-backend-api  # rebuild image with new dep
```

---

## 5. Makefile Targets (additions to `infra/Makefile`)

| Target | Command | Description |
|---|---|---|
| `build-backend-api` | `docker build -f backend-api/Dockerfile -t backend-api:dev .` | Build U1 image from repo root |
| `dev` | `$(COMPOSE_DEV) up` | Start stack with backend hot-reload |
| `dev-down` | `$(COMPOSE_DEV) down` | Stop dev stack |
| `shell-backend` | `$(COMPOSE) exec backend-api bash` | Shell into the running backend-api container |
| `logs-backend` | `$(COMPOSE) logs -f backend-api` | Tail backend-api logs |

`$(COMPOSE_DEV)` = `$(COMPOSE) -f infra/docker-compose.dev.yml`

---

## 6. Operational Runbook

### Check backend health

```bash
curl http://localhost:8000/health/live    # → {"status": "alive"}
curl http://localhost:8000/health/ready   # → {"status": "ready", "db": "ok", "redis": "ok"}
```

### View structured logs

```bash
make logs-backend
# JSON format in prod; console format when LOG_FORMAT=console
```

To filter by request_id:
```bash
make logs-backend | jq 'select(.request_id == "<uuid>")'
```

### Run migrations manually

```bash
# Apply all pending migrations
$(COMPOSE) run --rm migrations alembic upgrade head

# Show current migration state
$(COMPOSE) run --rm migrations alembic current

# Generate a new migration (after changing ORM models)
$(COMPOSE) run --rm migrations alembic revision --autogenerate -m "description"
```

### Restart backend after code change (no hot reload)

```bash
make build-backend-api
$(COMPOSE) up -d --no-deps backend-api
```

### Emergency: reset backend state (keep DB)

```bash
$(COMPOSE) restart backend-api
```

### Emergency: full reset (wipes DB and scans)

```bash
make reset   # prompts for confirmation; removes all named volumes
make up
```

---

## 7. Security Checklist (pre-deployment)

- [ ] `infra/.env` contains no `CHANGE_ME` values (`make check-env` validates this)
- [ ] `JWT_SECRET_KEY` is at least 32 characters of random data (`openssl rand -hex 32`)
- [ ] `INTERNAL_TOKEN` is at least 32 characters of random data
- [ ] `CORS_ORIGINS` is set to the actual frontend origin (not `localhost:4200`)
- [ ] `DATABASE_URL` uses `ssl=require` (not `ssl=prefer`) for any non-local deployment
- [ ] `LOG_FORMAT=json` in production
- [ ] `uv audit` passes with no critical vulnerabilities on the deployed lock file
- [ ] Postgres port is NOT published to the host on the production machine

---

## 8. Post-MVP Deployment Notes

When deploying to a VPS or PaaS:

1. **TLS**: Point a reverse proxy (Nginx/Caddy) at port 8000; the reverse proxy terminates TLS. U1 stays HTTP internally.
2. **Database TLS**: Set `DATABASE_URL` to `...?ssl=require&sslrootcert=/certs/ca.crt`.
3. **CORS**: Set `CORS_ORIGINS` to the deployed Angular frontend URL.
4. **Image registry**: Push `backend-api:dev` to a private registry; update `BACKEND_API_IMAGE` in `.env`.
5. **Secrets**: Migrate `JWT_SECRET_KEY` and `INTERNAL_TOKEN` to a secrets manager (e.g., Fly.io secrets, AWS Secrets Manager).
