# NonnasCookbook — Deployment Guide (PaaS Migration Stub)

This file documents the intended path from local Docker Compose to a cloud PaaS deployment. It is a **stub** — fill in the TODO sections before deploying to any public environment.

## Local → PaaS migration overview

| Local (Compose) | PaaS replacement |
|---|---|
| `pgvector/pgvector:pg17` container | Managed Postgres + pgvector (Supabase, Neon, Railway Postgres) |
| `redis:7-alpine` container | Managed Redis (Railway, Upstash) |
| `ollama` container | Fly.io GPU machine or model API (if budget allows) |
| `recipe-scans` named volume | S3-compatible object storage (Fly.io Tigris, Cloudflare R2) |
| `.env` file | Platform env var dashboard / secrets manager |
| `make backup` | Managed DB point-in-time backups + object storage versioning |

## PaaS evaluation criteria

TODO: choose between Fly.io, Railway, and Render. Evaluation factors:

- **Fly.io**: GPU machines available for Ollama; Tigris object storage; strong Postgres + pgvector support.
- **Railway**: simple UX; managed Postgres + Redis; no native GPU support (self-hosted Ollama on a separate VM needed).
- **Render**: free tier available; managed Postgres; no GPU machines.

## Steps for Fly.io deployment (TODO)

1. `fly launch` for backend-api, extraction-worker, meal-plan-worker
2. Provision `fly postgres` cluster with pgvector extension
3. Provision `fly redis` or Upstash
4. Create Fly.io machine with GPU for Ollama
5. Provision Tigris bucket for recipe-scans; update U1's storage client to use `boto3` against Tigris endpoint
6. Move all secrets from `infra/.env` to `fly secrets set`
7. Deploy with `docker-compose.prod.yml` overrides applied

## Restore procedure

Run from the repo root. Define `COMPOSE` as the Makefile does:

```bash
COMPOSE="docker compose --project-directory infra -f infra/docker-compose.yml"

# 1. Copy dump into the container
${COMPOSE} cp infra/backups/backup-YYYYMMDD/db.dump postgres:/tmp/db.dump

# 2. Restore using container-side env vars (already injected from env_file: .env)
${COMPOSE} exec postgres sh -c \
  'pg_restore -U "$POSTGRES_USER" -d "$POSTGRES_DB" --clean --if-exists /tmp/db.dump'

# 3. Clean up
${COMPOSE} exec postgres rm /tmp/db.dump

# 4. Restore scan images
SCANS_VOLUME="nonnas-cookbook_recipe-scans"
docker run --rm \
  -v "${SCANS_VOLUME}:/target" \
  -v "$(pwd)/infra/backups/backup-YYYYMMDD:/backup:ro" \
  alpine tar -xzf /backup/recipe-scans.tar.gz -C /target
```
