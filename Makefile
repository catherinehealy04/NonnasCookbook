# NonnasCookbook — convenience targets
# All targets run from the repo root. Compose is invoked with --project-directory
# infra so that relative paths in docker-compose.yml resolve from infra/.
.PHONY: up up-full up-limited down logs ps build env check-env backup \
        shell-db shell-redis reset help

COMPOSE := docker compose --project-directory infra -f infra/docker-compose.yml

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
    "REDIS_PASSWORD", "JWT_SECRET", "INTERNAL_API_TOKEN",
    "EXTRACTION_LLM_MODEL", "PLAN_LLM_MODEL", "EMBEDDING_MODEL",
    "MODEL_MODE", "PGVECTOR_IMAGE_TAG",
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

# ── Help ──────────────────────────────────────────────────────────────────────

help:  ## Show this help
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) \
	  | awk 'BEGIN {FS = ":.*?## "}; {printf "  \033[36m%-15s\033[0m %s\n", $$1, $$2}'

.DEFAULT_GOAL := help
