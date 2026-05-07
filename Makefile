# NonnasCookbook — convenience targets
# All targets run from the repo root. Compose is invoked with --project-directory
# infra so that relative paths in docker-compose.yml resolve from infra/.
.PHONY: up up-full up-limited down logs ps build env check-env backup \
        shell-db shell-redis reset help \
        build-backend-api dev dev-down shell-backend logs-backend

COMPOSE     := docker compose --project-directory infra -f infra/docker-compose.yml
COMPOSE_DEV := $(COMPOSE) -f infra/docker-compose.dev.yml

# ── Stack management ──────────────────────────────────────────────────────────

up: check-env  ## Start core stack (no Ollama; MODEL_MODE=stub default)
	$(COMPOSE) up -d

up-full: check-env  ## Start full stack with Ollama (set MODEL_MODE=strict in infra/.env for real AI)
	COMPOSE_PROFILES=with-ollama $(COMPOSE) \
	  -f infra/docker-compose.with-ollama.yml up -d

up-limited: check-env  ## Start core stack with hard resource limits
	$(COMPOSE) -f infra/docker-compose.limits.yml up -d

down:  ## Stop stack; volumes are preserved
	$(COMPOSE) down

reset:  ## DANGER: stop stack and destroy all volumes (data loss)
	@echo "WARNING: this will destroy all volumes including the database and scan images."
	@read -p "Type 'yes' to continue: " confirm && [ "$$confirm" = "yes" ] || exit 1
	$(COMPOSE) down -v

# ── Observability ─────────────────────────────────────────────────────────────

logs:  ## Stream logs from all services
	$(COMPOSE) logs -f

ps:  ## Show service status
	$(COMPOSE) ps

# ── Build ─────────────────────────────────────────────────────────────────────

build:  ## Build all local service images
	$(COMPOSE) build

# ── Environment ──────────────────────────────────────────────────────────────

env:  ## Copy infra/.env.example → infra/.env (then edit to fill in CHANGE_ME values)
	@if [ -f infra/.env ]; then \
	  echo "infra/.env already exists. Delete it first if you want a fresh copy."; \
	  exit 1; \
	fi
	cp infra/.env.example infra/.env
	@echo "Created infra/.env — edit it to replace every CHANGE_ME value."

check-env:  ## Validate required env vars are set in infra/.env
	@python3 - << 'PYEOF'
import pathlib, sys
env_file = pathlib.Path("infra/.env")
if not env_file.exists():
    print("ERROR: infra/.env not found. Run: make env", file=sys.stderr)
    sys.exit(1)
required = [
    "POSTGRES_USER", "POSTGRES_PASSWORD", "POSTGRES_DB",
    "REDIS_PASSWORD", "JWT_SECRET_KEY", "INTERNAL_TOKEN",
    "EXTRACTION_LLM_MODEL", "PLAN_LLM_MODEL", "EMBEDDING_MODEL",
    "MODEL_MODE", "PGVECTOR_IMAGE_TAG",
    "DATABASE_URL", "DATABASE_URL_RAW",
]
lines = env_file.read_text().splitlines()
defined = {}
for line in lines:
    line = line.strip()
    if line and not line.startswith("#") and "=" in line:
        k, _, v = line.partition("=")
        defined[k.strip()] = v.strip()
missing = [k for k in required if not defined.get(k) or "CHANGE_ME" in defined.get(k, "")]
if missing:
    print("ERROR: the following required vars are missing or still set to CHANGE_ME in infra/.env:", file=sys.stderr)
    for k in missing:
        print(f"  {k}", file=sys.stderr)
    sys.exit(1)
print("check-env: all required vars are set.")
PYEOF

# ── Data operations ───────────────────────────────────────────────────────────

backup:  ## Backup Postgres + recipe scan volume to infra/backups/
	bash infra/scripts/backup.sh

# ── Shells ────────────────────────────────────────────────────────────────────

shell-db:  ## Open a psql shell inside the postgres container
	$(COMPOSE) exec postgres sh -lc 'psql -U "$$POSTGRES_USER" -d "$$POSTGRES_DB"'

shell-redis:  ## Open a redis-cli shell inside the redis container
	$(COMPOSE) exec redis sh -lc 'redis-cli --no-auth-warning -a "$$REDIS_PASSWORD"'

# ── Backend API (U1) ──────────────────────────────────────────────────────────

build-backend-api: check-env  ## Build backend-api Docker image from repo root
	DOCKER_BUILDKIT=1 docker build \
	  -f backend-api/Dockerfile \
	  --build-arg BUILDKIT_INLINE_CACHE=1 \
	  -t backend-api:dev \
	  .

dev: check-env  ## Start stack with backend-api hot-reload (dev overlay)
	$(COMPOSE_DEV) up

dev-down:  ## Stop dev stack
	$(COMPOSE_DEV) down

shell-backend:  ## Open a bash shell inside the running backend-api container
	$(COMPOSE) exec backend-api bash

logs-backend:  ## Tail backend-api logs
	$(COMPOSE) logs -f backend-api

# ── Help ──────────────────────────────────────────────────────────────────────

help:  ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) \
	  | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-15s\033[0m %s\n", $$1, $$2}'

.DEFAULT_GOAL := help
