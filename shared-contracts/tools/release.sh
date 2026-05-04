#!/usr/bin/env bash
# Release driver (DP-U0-EVO-01).
# Reads version from pyproject.toml, runs validate_release.py, writes
# CHANGELOG.md entry. On first release: no diff, no migration guide.
# On subsequent releases with a major bump: generates migration-guide template.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "${SCRIPT_DIR}/.." && pwd)"
cd "${ROOT}"

# Read version.
VERSION="$(python3 - <<'EOF'
import tomllib, pathlib
d = tomllib.loads(pathlib.Path("pyproject.toml").read_text())
print(d["project"]["version"])
EOF
)"

echo "==> releasing shared-contracts ${VERSION}"

# Run validate_release.py (exits 1 on breaking changes without major bump).
DIFF_OUTPUT="$(python3 -m tools.validate_release 2>&1)" || {
  echo "${DIFF_OUTPUT}"
  echo "ERROR: validate_release failed; aborting release." >&2
  exit 1
}
echo "${DIFF_OUTPUT}"

# Determine if this is the first release (no prior snapshot for an earlier ver).
IS_FIRST_RELEASE=false
SNAPSHOT_DIR="${SCRIPT_DIR}/_release_snapshots"
PRIOR_COUNT=$(find "${SNAPSHOT_DIR}" -name "*.json" | grep -v "${VERSION}.json" | wc -l | tr -d '[:space:]')
if [[ "${PRIOR_COUNT}" == "0" ]]; then
  IS_FIRST_RELEASE=true
fi

# Detect major bump (for migration guide generation).
IS_MAJOR_BUMP=false
if [[ "${IS_FIRST_RELEASE}" == "false" ]]; then
  CURRENT_MAJOR="${VERSION%%.*}"
  # Grab the most recent prior snapshot version from filenames.
  PREV_VERSION=$(find "${SNAPSHOT_DIR}" -name "*.json" ! -name "${VERSION}.json" | sort | tail -1 | xargs basename .json 2>/dev/null || true)
  PREV_MAJOR="${PREV_VERSION%%.*}"
  if [[ "${CURRENT_MAJOR}" != "${PREV_MAJOR}" ]]; then
    IS_MAJOR_BUMP=true
  fi
fi

# Migration guide (only for non-first major bumps).
MIGRATION_GUIDE="${ROOT}/aidlc-docs/construction/U0-shared-contracts/code/migration-guide-${VERSION}.md"
if [[ "${IS_MAJOR_BUMP}" == "true" ]]; then
  python3 -c "
import pathlib, string, sys
tmpl = pathlib.Path('aidlc-docs/construction/U0-shared-contracts/code/migration-guide-template.md').read_text()
out = tmpl.replace('{{VERSION}}', '${VERSION}').replace('{{PREV_VERSION}}', '${PREV_VERSION:-?}')
pathlib.Path('${MIGRATION_GUIDE}').write_text(out)
print('migration guide template written: ${MIGRATION_GUIDE}')
"
  # Section completeness check: template must not contain uncompleted {{...}} placeholders.
  if grep -qE '\{\{[^}]+\}\}' "${MIGRATION_GUIDE}"; then
    echo "ERROR: migration guide still has unfilled placeholders." >&2
    grep -nE '\{\{[^}]+\}\}' "${MIGRATION_GUIDE}" >&2
    exit 1
  fi
fi

# CHANGELOG entry.
DATE="$(date +%Y-%m-%d)"
CHANGELOG="${ROOT}/CHANGELOG.md"
if [[ "${IS_FIRST_RELEASE}" == "true" ]]; then
  ENTRY="## [${VERSION}] — ${DATE}\n\nInitial release."
else
  ENTRY="## [${VERSION}] — ${DATE}\n\nSee diff above. $([ '${IS_MAJOR_BUMP}' == 'true' ] && echo 'See migration guide.' || echo '')"
fi

# Prepend the new entry after the [Unreleased] header.
python3 - <<PYEOF
import pathlib, re
cl = pathlib.Path("CHANGELOG.md").read_text()
unreleased_pos = cl.find("## [Unreleased]")
if unreleased_pos == -1:
    print("WARNING: no [Unreleased] section found in CHANGELOG.md", flush=True)
else:
    insert_at = cl.find("\n", unreleased_pos) + 1
    entry = "\n${ENTRY}\n"
    cl = cl[:insert_at] + entry + cl[insert_at:]
    pathlib.Path("CHANGELOG.md").write_text(cl)
    print(f"CHANGELOG.md updated for {VERSION}")
PYEOF

echo "==> release ${VERSION} checks passed."
