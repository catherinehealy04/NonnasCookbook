#!/usr/bin/env bash
# Manual backup: pg_dump + recipe scan volume tar.
# Usage: make backup  (invoked from repo root via Makefile)
# Output: infra/backups/backup-YYYYMMDD-HHMMSS/
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
INFRA_DIR="${SCRIPT_DIR}/.."

# Source infra/.env so POSTGRES_USER, POSTGRES_DB, etc. are available
# in this shell process. The script does not rely on inheriting Compose env vars.
# shellcheck disable=SC1091
set -a
source "${INFRA_DIR}/.env"
set +a

TIMESTAMP="$(date +%Y%m%d-%H%M%S)"
BACKUP_DIR="${INFRA_DIR}/backups/backup-${TIMESTAMP}"
mkdir -p "${BACKUP_DIR}"

# Use the same Compose flags as the Makefile so the right project/file is used.
COMPOSE="docker compose --project-directory ${INFRA_DIR} -f ${INFRA_DIR}/docker-compose.yml"

echo "==> backing up Postgres (${POSTGRES_DB})..."
${COMPOSE} exec -T postgres pg_dump \
  -U "${POSTGRES_USER}" \
  -d "${POSTGRES_DB}" \
  --format=custom \
  --file="/tmp/db-${TIMESTAMP}.dump"
${COMPOSE} cp "postgres:/tmp/db-${TIMESTAMP}.dump" "${BACKUP_DIR}/db.dump"
${COMPOSE} exec -T postgres rm "/tmp/db-${TIMESTAMP}.dump"

echo "==> backing up recipe scans volume..."
# Volume name format: {compose-project-name}_{volume-name}.
# Project name is fixed to 'nonnas-cookbook' by the name: field in docker-compose.yml.
# If you change the project name, update SCANS_VOLUME below.
SCANS_VOLUME="nonnas-cookbook_recipe-scans"
docker run --rm \
  -v "${SCANS_VOLUME}:/source:ro" \
  -v "${BACKUP_DIR}:/backup" \
  alpine tar -czf /backup/recipe-scans.tar.gz -C /source .

echo "==> backup complete: ${BACKUP_DIR}"
echo "    db.dump          $(du -sh "${BACKUP_DIR}/db.dump" | cut -f1)"
echo "    recipe-scans.tar.gz  $(du -sh "${BACKUP_DIR}/recipe-scans.tar.gz" | cut -f1)"
