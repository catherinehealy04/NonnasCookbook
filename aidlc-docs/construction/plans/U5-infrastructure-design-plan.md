# U5 Infrastructure — Infrastructure Design Plan

**Unit**: U5 Infrastructure (`infra/`)
**Stage**: Infrastructure Design
**NFR Design source**: `aidlc-docs/construction/U5-infrastructure/nfr-design/`

**Context**: All major decisions are resolved. Two small operational concerns remain before generating the final Compose YAML and deployment architecture documents.

---

## SECTION 1 — Container Log Rotation

### Question 1
Docker's default `json-file` log driver writes to disk with no size cap. On a developer laptop running the full stack, a worker processing AI jobs can produce large logs quickly.

A) **Per-service `logging:` block in `docker-compose.yml`** — set `json-file` with `max-size: 10m` and `max-file: 5` on each long-running service. Caps logs at ~50 MB per service with no Docker daemon changes required (no root access, no daemon restart). *(Recommended — self-contained in the Compose file, portable.)*
B) **Document `daemon.json` configuration** — add a `README` note instructing the developer to set `{"log-driver": "json-file", "log-opts": {"max-size": "10m", "max-file": "5"}}` in `/etc/docker/daemon.json`. Applies globally but requires daemon restart and root access.
C) **No log rotation** — rely on the developer to run `docker compose logs --tail 100` rather than reading raw files. Fine for short-lived dev sessions; risky over long runs.
X) Other (please describe after [Answer]: tag below)

[Answer]: A

---

## SECTION 2 — Postgres Backup Triggering

### Question 2
`infra/scripts/backup.sh` runs `pg_dump` + `tar` of the scan volume. How should it be invoked?

A) **Manual via `make backup`** — developer runs it on demand. Simple; no extra container or cron job. `README` documents a recommended weekly cadence. *(Recommended for a local-only portfolio project — a cron daemon adds complexity with no real benefit when there are no production users.)*
B) **Dedicated `backup` container** with a cron schedule (e.g., `ofelia` or `mcuadros/ofelia`). Runs automatically on a schedule while the stack is up. Adds one more service to the Compose file.
C) **Host cron job** — developer adds a line to their system crontab pointing at `make backup`. Automated but requires manual setup per machine.
X) Other (please describe after [Answer]: tag below)

[Answer]: A

---

Once answered I will generate:
- `aidlc-docs/construction/U5-infrastructure/infrastructure-design/infrastructure-design.md` — full annotated Compose YAML spec for every service
- `aidlc-docs/construction/U5-infrastructure/infrastructure-design/deployment-architecture.md` — environment diagram, operational runbook, Makefile target reference
