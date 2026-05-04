# U5 Infrastructure — NFR Design Plan

**Unit**: U5 Infrastructure (`infra/`)
**Stage**: NFR Design
**NFR Requirements source**: `aidlc-docs/construction/U5-infrastructure/nfr-requirements/`

**Context**: U5 is pure infrastructure configuration — no application code. NFR Design translates the NFR requirements into concrete Compose YAML patterns, health-check definitions, restart policies, and the logical component wiring diagram. The five open design decisions below are the only areas with genuine alternatives; everything else flows directly from the approved NFR requirements.

---

## Instructions

Please fill in the letter choice after each `[Answer]:` tag. Choose X and describe if none fit.

---

## SECTION 1 — Container Restart Policy

### Question 1
What restart policy should U5 apply to the long-running services (U1, U2, U3, Postgres, Redis, Ollama)?

A) **`restart: unless-stopped`** — container restarts automatically on crash or Docker daemon restart, but stays stopped if you explicitly ran `docker compose stop`. Good for local dev where you want the stack to recover from accidental crashes without auto-starting on machine boot. *(Recommended — balances convenience with control.)*
B) **`restart: on-failure`** with a max retry count (e.g. `on-failure:3`) — only restarts on non-zero exit; stops retrying after 3 attempts. Better at surfacing misconfiguration (e.g. bad env vars make a container crash-loop three times then stop loudly).
C) **`restart: always`** — restarts on every exit including `docker compose stop`. Combined with Docker daemon `--restart=always`, the whole stack comes back on machine reboot. Useful if the stack should always be running.
X) Other (please describe after [Answer]: tag below)

[Answer]: A

---

## SECTION 2 — Worker Health-Check and MODEL_MODE=strict Behaviour

### Question 2
How should U2/U3 workers signal "unhealthy" in `MODEL_MODE=strict` when the required model artefacts are missing or hash-mismatched at startup?

The unit definition says: "missing or version-mismatched artefacts MUST fail container startup (or fail the readiness probe so the container is marked unhealthy)."

A) **Exit non-zero at startup** — the worker's entrypoint script checks for artefacts before starting the main process and calls `sys.exit(1)` if they are absent/mismatched. The container exits immediately; Docker's restart policy surfaces the failure in logs. No health-check needed — the container simply doesn't start. *(Recommended — simplest; crash-on-startup is unambiguous and easy to diagnose.)*
B) **Start the process, then fail the health-check** — the worker starts, exposes a `GET /health` endpoint, and returns `503` until artefacts are confirmed loaded. Docker marks the container `unhealthy` after the grace period. Compose can declare `depends_on: condition: service_healthy` on anything that needs healthy workers.
C) **Both A and B** — exit non-zero for hash mismatch (hard error); return unhealthy probe for soft errors like a slow model load. More nuanced but more code.
X) Other (please describe after [Answer]: tag below)

[Answer]: A

---

## SECTION 3 — Redis `maxmemory-policy` for a Job Queue

### Question 3
`noeviction` vs `allkeys-lru` as the Redis eviction policy — which is correct for a job queue?

The NFR requirements set `maxmemory 512mb` with `maxmemory-policy allkeys-lru`. However, `allkeys-lru` will silently evict the oldest key (which could be a queued job) when memory fills up. For a job queue, silent job loss is worse than a loud error.

A) **Change to `noeviction`** — when memory fills up, Redis returns an error on new writes instead of evicting existing keys. The producer (U1) gets an explicit error and can retry or alert. No silent job loss. *(Recommended — job queues should fail loudly rather than lose work silently.)*
B) **Keep `allkeys-lru`** — for an MVP queue of < 1 000 jobs and 512 MB cap, hitting the limit in practice is almost impossible. The LRU policy is fine as a safety valve and simplifies cache-and-queue co-use.
C) **`volatile-lru`** — only evict keys that have an explicit TTL set. Queue items (no TTL) are never evicted; only cache entries (with TTL) are. Requires discipline in setting TTLs on every cache key.
X) Other (please describe after [Answer]: tag below)

[Answer]: A

---

## SECTION 4 — PostgreSQL Connection Pooling

### Question 4
Should U5 include a PgBouncer container, or rely solely on SQLAlchemy's built-in connection pool in U1?

U1 will use async SQLAlchemy (FastAPI + asyncpg). With a single-process FastAPI instance, SQLAlchemy's pool is sufficient. PgBouncer adds value when multiple processes or services connect simultaneously.

A) **SQLAlchemy pool only — no PgBouncer.** U1 manages its own pool (`pool_size=10`, `max_overflow=20` as starting defaults in U1's config). Postgres `max_connections=100` is more than enough headroom for one FastAPI process. *(Recommended for MVP — PgBouncer adds operational complexity with no benefit at this scale.)*
B) **Add a PgBouncer container in transaction-pooling mode.** Reduces Postgres connection count when multiple U1 replicas or background processes connect. Useful if U1 is ever scaled horizontally or if pgvector indexing jobs run concurrently.
C) **Decide at U1's NFR Requirements stage.** U5 reserves a service slot for PgBouncer (commented out) and documents the integration point, but doesn't wire it up now.
X) Other (please describe after [Answer]: tag below)

[Answer]: A

---

## SECTION 5 — Ollama Host-Port Exposure

### Question 5
Should the Ollama container expose its API port (`11434`) on the host for local debugging?

U2 and U3 reach Ollama exclusively via `data-net` (Docker internal). Exposing `11434` on `localhost` lets you run `curl http://localhost:11434/api/tags` or use the Ollama desktop client without `docker exec`.

A) **Expose `11434` on host in `dev` mode only** — `ports: ["11434:11434"]` on the `ollama` service (which is already `profiles: [with-ollama]`). Not exposed in any production override. *(Recommended — useful for local debugging with zero security risk since it's localhost-only.)*
B) **Never expose on host** — Ollama is reachable only via `docker exec` or from inside the `data-net`. Reduces attack surface even on localhost.
C) **Expose by default but document the risk** — developer can comment it out.
X) Other (please describe after [Answer]: tag below)

[Answer]: A

---

## Next Steps

Once all answers are provided, I will:
1. Validate answers for contradictions
2. Generate `aidlc-docs/construction/U5-infrastructure/nfr-design/nfr-design-patterns.md`
3. Generate `aidlc-docs/construction/U5-infrastructure/nfr-design/logical-components.md`
4. Present the NFR Design completion message for approval
