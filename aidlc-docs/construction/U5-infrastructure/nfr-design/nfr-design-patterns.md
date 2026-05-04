# U5 Infrastructure — NFR Design Patterns

**Unit**: U5 Infrastructure (`infra/`)
**Approved**: 2026-05-03
**Answers**: Q1=A, Q2=A, Q3=A, Q4=A, Q5=A

All patterns in this document translate directly to `infra/docker-compose.yml` configuration or to brief supporting scripts. There is no application code in U5.

---

## DP-U5-RESTART-01 — `unless-stopped` Restart Policy

**Drives**: NFR-U5-PROF-01, Q1=A.

Apply to every long-running service: Postgres, Redis, U1, U2, U3, Ollama.

```yaml
# Applied to every long-running service
restart: unless-stopped
```

**Not applied to**:
- `migrations` — one-shot; exits 0 on success; no restart needed.
- `ollama-init` — one-shot; exits 0 after successful pulls; no restart needed.

**Why `unless-stopped` over `on-failure`**: `on-failure` would halt the container after N retries even if the underlying cause (e.g., Postgres not yet ready) resolves itself. `unless-stopped` keeps retrying indefinitely until `docker compose stop` is explicitly called, which is the expected dev experience.

---

## DP-U5-STRICT-01 — Worker Exit-Non-Zero for MODEL_MODE=strict

**Drives**: NFR-U5-PROF-03 (MODEL_MODE), Q2=A; cross-unit obligation to U2, U3.

When `MODEL_MODE=strict`, U2/U3 entrypoint scripts perform artefact checks **before** starting the worker process. If any check fails, the script calls `sys.exit(1)`.

```bash
# infra/scripts/check_artefacts.sh (used by U2 and U3 entrypoints)
#!/usr/bin/env bash
set -euo pipefail

if [ "${MODEL_MODE:-stub}" = "strict" ]; then
  ARTEFACT_DIR="${MODEL_ARTEFACT_DIR:-/artefacts}"
  MANIFEST="${ARTEFACT_DIR}/manifest.json"

  if [ ! -f "${MANIFEST}" ]; then
    echo "ERROR: artefact manifest not found at ${MANIFEST}" >&2
    exit 1
  fi

  # Hash check delegated to the ml_artefacts loader (U6); this script
  # exits non-zero if the loader's __init__ raises an error.
  python3 -c "import ml_artefacts; ml_artefacts.validate()" || {
    echo "ERROR: artefact validation failed" >&2
    exit 1
  }
fi
```

In `MODEL_MODE=stub`, the script is a no-op. The `restart: unless-stopped` policy means a strict-mode failure shows up as a crash loop in `docker compose logs`, which is intentional — it signals to the developer that artefacts are missing.

**Cross-unit obligation recorded here**: U2 and U3 must import and call `ml_artefacts.validate()` in their entrypoints. This obligation is mirrored in U2/U3 Functional Design when those units reach that stage.

---

## DP-U5-REDIS-02 — `noeviction` for Job Queue Integrity

**Drives**: NFR-U5-REDIS-05 (revised from `allkeys-lru`), Q3=A.

The approved NFR requirements set `maxmemory-policy allkeys-lru`. This pattern corrects that: a job queue must never silently drop entries. `noeviction` causes Redis to return `OOM command not allowed` when memory fills, which U1's queue-enqueue code can catch and surface as a 5xx with a clear log line.

```conf
# infra/redis/redis.conf
maxmemory 512mb
maxmemory-policy noeviction   # corrected from allkeys-lru
```

**NFR-U5-REDIS-05 is amended** by this design decision: replace `maxmemory-policy allkeys-lru` with `maxmemory-policy noeviction` in `redis.conf`.

**Why not `volatile-lru`**: Requires setting TTLs on every cache key — a discipline constraint that is easy to violate. `noeviction` is stricter but explicit.

---

## DP-U5-POOL-01 — SQLAlchemy Pool, No PgBouncer

**Drives**: NFR-U5-PG-04, Q4=A; cross-unit configuration note to U1.

U5 does not include a PgBouncer service. U1 manages all Postgres connections via its async SQLAlchemy pool.

**Compose-side record** (comment in `docker-compose.yml`):
```yaml
# No PgBouncer in this stack. U1 uses asyncpg + SQLAlchemy pool.
# Postgres max_connections=100; pool_size=10, max_overflow=20 are
# configured in U1's database settings. Add PgBouncer here if U1
# is ever run with more than one replica.
```

**Cross-unit note to U1 NFR Requirements**: U1 must configure `pool_size=10`, `max_overflow=20` as starting defaults and document how to tune them. U5 reserves no connection budget for U2/U3 direct DB connections (they use read-only Postgres connections separately — budgeted in Postgres `max_connections=100`).

---

## DP-U5-OLLAMA-02 — Host Port on `with-ollama` Profile Only

**Drives**: NFR-U5-OLLAMA-04, Q5=A.

The `ollama` service exposes port `11434` on the host exclusively when the `with-ollama` profile is active. The `docker-compose.prod.yml` override does not include `ports:` for Ollama.

```yaml
# In docker-compose.yml, inside the ollama service block:
profiles: [with-ollama]
ports:
  - "127.0.0.1:11434:11434"   # explicit localhost binding; not in prod override
```

**Why explicit `127.0.0.1`**: Docker does not guarantee localhost-only binding by default on all platforms. Using `127.0.0.1:11434:11434` makes the restriction explicit and portable across Docker Desktop (Mac/Windows) and Linux hosts.

---

## DP-U5-HEALTH-01 — Health-Check Definitions per Service Type

**Drives**: NFR-U5-MIG-03 (migrations depends on postgres healthy), NFR-U5-NET-05.

Each service class gets its own health-check pattern:

### Persistent services (Postgres, Redis)

```yaml
postgres:
  healthcheck:
    test: ["CMD-SHELL", "pg_isready -U ${POSTGRES_USER} -d ${POSTGRES_DB}"]
    interval: 5s
    timeout: 5s
    retries: 10
    start_period: 10s

redis:
  healthcheck:
    test: ["CMD-SHELL", "redis-cli --no-auth-warning -a \"${REDIS_PASSWORD}\" ping | grep PONG"]
    interval: 5s
    timeout: 3s
    retries: 10
    start_period: 5s
```

### Application services (U1, U2, U3)

```yaml
backend-api:   # U1
  healthcheck:
    test: ["CMD-SHELL", "curl -sf http://localhost:8000/health || exit 1"]
    interval: 10s
    timeout: 5s
    retries: 5
    start_period: 20s

extraction-worker:   # U2
  healthcheck:
    test: ["CMD-SHELL", "pgrep -f 'python.*worker' || exit 1"]
    interval: 10s
    timeout: 3s
    retries: 3
    start_period: 15s
    # Note: MODEL_MODE=strict failure causes container exit, not healthcheck failure.
    # Unhealthy state only reached if the process dies after startup.
```

U3 uses the same health-check pattern as U2.

### One-shot services (migrations, ollama-init)

No `healthcheck:` block. Compose uses `condition: service_completed_successfully` (exit code 0) rather than a health probe.

### Ollama

```yaml
ollama:
  healthcheck:
    test: ["CMD-SHELL", "curl -sf http://localhost:11434/api/tags || exit 1"]
    interval: 15s
    timeout: 10s
    retries: 5
    start_period: 30s   # model loading on first start takes time
```

---

## DP-U5-ENV-01 — Compose Variable Interpolation vs Config File

**Drives**: NFR-U5-REDIS-04, NFR-U5-SEC-04.

**Rule**: Secrets that need env var expansion are passed via Compose `command:` or `environment:` — never embedded as literal `${VAR}` inside bind-mounted config files, because Redis, Postgres, and other services do not expand shell variables in config files.

| Secret | Mechanism |
|---|---|
| `REDIS_PASSWORD` | `command: redis-server /path/redis.conf --requirepass "${REDIS_PASSWORD}"` |
| `POSTGRES_PASSWORD` | Compose built-in `POSTGRES_PASSWORD` env var (the official image reads this) |
| `POSTGRES_USER`, `POSTGRES_DB` | Same — official Postgres image reads from env |
| `JWT_SECRET`, `INTERNAL_API_TOKEN` | Passed to U1/U2/U3 via `environment:` in Compose, sourced from `.env` |

**Postgres** does not need a `command:` override for credentials — the `postgres:17` and `pgvector/pgvector:pg17` images read `POSTGRES_USER`, `POSTGRES_PASSWORD`, `POSTGRES_DB` directly from the environment, which Compose sources from `env_file`.

---

## Patterns NOT Used — and Why

| Pattern | Why excluded |
|---|---|
| PgBouncer connection pooler | Single FastAPI process; SQLAlchemy pool is sufficient (Q4=A) |
| Kubernetes/Helm | Single-machine dev; Compose overhead is zero (TS-U5-01) |
| mTLS between services | Local dev stack; network isolation + shared-secret token is sufficient |
| Redis Cluster / Sentinel | Single Redis node; no HA needed for an MVP queue |
| Docker Secrets (Swarm) | Requires `docker stack deploy`; `.env` is simpler for a solo developer |
| Worker health-check probe for artefact validation | Exit-non-zero at startup is cleaner and needs no HTTP server in the worker (Q2=A) |
