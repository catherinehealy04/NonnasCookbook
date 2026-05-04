# U0 Shared Contracts — Tech Stack Decisions

This document records every technology choice for U0, the rationale, and the NFR or business rule that drove it. It is a companion to `nfr-requirements.md`; an entry here that contradicts a rule there is a defect.

Format per decision:

> **Decision**: what we chose
> **Rejected alternatives**: what we considered and why we passed
> **Driven by**: NFR / BR references
> **Reversibility**: how hard it is to change later

---

## 1. Language & Runtime

### TS-U0-01 — Python ==3.12.\*

**Decision**: Pin to Python 3.12 (any patch version; no minor wiggle).

**Rejected alternatives**:
- Python 3.11 — supported, but no real reason to use it over 3.12 in 2026 and we'd give up some typing improvements.
- Python 3.13 — stable, but pinning bleeding-edge propagates to U1/U2/U3 with no benefit at this scale.
- Range like `>=3.11,<4.0` — risks "works on 3.11 dev, fails on 3.12 CI" surprises in transitive deps.

**Driven by**: NFR-U0-MAINT-01 (deterministic builds, single-version pin).

**Reversibility**: Easy. Bump the pin, regenerate the lockfile, rebuild Docker images, redeploy. The bump propagates to U1/U2/U3 automatically because they install U0 with this constraint.

---

## 2. Validation Library

### TS-U0-02 — Pydantic v2 (`pydantic>=2.X,<3.0`) installed via lockfile

**Decision**:
- `pyproject.toml`: `pydantic>=2.X,<3.0` (`X` is the current minor at the time of this writing).
- `uv.lock` committed, used by `uv sync --frozen` in CI and in Docker builds.
- Bumps are deliberate PRs that regenerate the lockfile.

**Rejected alternatives**:
- Pydantic v1 — older, slower, missing the JSON-validator improvements that BR-BASE-05 (selective per-field `Strict`) relies on.
- `attrs` + `cattrs` — viable, but no FastAPI-ecosystem leverage; would force U1 to translate at the boundary.
- `dataclasses` + custom validators — too much hand-rolled work for the validation rigour we want.
- Pin to exact version (`pydantic==2.X.Y`) without a lockfile — works but loses the "compatible-but-controlled" range that lets a downstream consumer install a newer compatible minor in their own lockfile if they really need to.

**Driven by**: Q10:A (Pydantic v2 explicit), NFR-U0-MAINT-02 (lockfile-deterministic), BR-BASE-01..06.

**Reversibility**:
- Minor bumps: easy. PR retitles, lockfile regenerates, CI gates the change.
- Major bump (Pydantic v3 if/when): expensive. Major Pydantic releases reshape `model_config`, validator decorators, and JSON Schema generation. A v3 migration would itself be a U0 major bump per BR-BASE-06.

---

## 3. Serialisation Format for the LabelRegistry

### TS-U0-03 — YAML, loaded with `yaml.safe_load`

**Decision**: Each registry dimension is a YAML file under `shared_contracts/registries/{dimension}.yaml`. Loading uses `PyYAML`'s `yaml.safe_load`.

**Rejected alternatives**:
- TOML / `tomllib` (stdlib) — zero new deps, but registry files have lots of repeated structure (per-label `introduced_in`, `deprecated_in`, `display_name`) that TOML's array-of-tables makes verbose. YAML's list-of-mappings is the natural shape.
- JSON — no comments. Registry files benefit from inline notes (e.g., "this label was added when Catherine started tagging by season"). Comments survive in YAML.
- Hard-coded Python — terrible for tooling (the frontend filter UI has to be able to read the registry without running Python).
- A database — defeats the "ships inside U0" requirement.
- `ruamel.yaml` — heavier than `PyYAML`, no advantage at this scale.

**Driven by**: Q9:B (≤2 runtime deps; PyYAML is the second), Q5:E (registry pattern itself), BR-REG-* rules.

**Reversibility**: Moderate. Switching format would require a one-time conversion script; the loader API in U6 does not need to change because it returns parsed `LabelRegistry` objects, not raw YAML.

---

## 4. Runtime Dependencies (full list)

| Package | Version constraint | Rationale | Driven by |
|---|---|---|---|
| `pydantic` | `>=2.X,<3.0` | Validation, JSON Schema, BR-BASE-* enforcement | TS-U0-02 |
| `PyYAML` | `>=6.0,<7.0` | LabelRegistry file parsing | TS-U0-03 |

**That's all.** Everything else (`uuid`, `datetime`, `enum`, `typing`, `pathlib`, `re`) is stdlib. No additional runtime deps may be added without a Tech-Stack Decision entry and a Maintainability NFR re-check.

**Driven by**: NFR-U0-MAINT-03 (≤2 runtime deps).

---

## 5. Test Stack

### TS-U0-04 — pytest + Hypothesis + pytest-benchmark

**Decision**:
- `pytest` for the test runner.
- `Hypothesis` for property-based tests (PBT-01..PBT-12).
- `pytest-benchmark` for microbenchmarks (NFR-U0-PERF-* and NFR-U0-MEM-*).
- `tracemalloc` (stdlib) for memory measurements.

**Hypothesis profiles** (registered in `tests/conftest.py`):
- `dev` — 50 examples; default for local `pytest` runs.
- `ci` — 100 examples; default in default-CI profile.
- `nightly` — 1000 examples; runs in a separate nightly workflow.

**Rejected alternatives**:
- `unittest` — no parametrisation ergonomics, no Hypothesis integration.
- `nose2` — abandoned.
- Custom fuzz harness — Hypothesis already does this with shrinking and reproducibility.

**Driven by**: PBT extension (full); NFR-U0-MAINT-04.

**Reversibility**: Easy.

---

## 6. Static Analysis

### TS-U0-05 — ruff for lint + format; mypy strict for types; tools/check_regex.py for ReDoS hygiene

**Decision**:
- `ruff` (lint + format) configured for Python 3.12 with rules covering pep8, imports, common bugs, and security (`S` rules where they make sense).
- `mypy --strict` for type checking. Cross-process models are fully typed; type-check failures break CI.
- A small in-repo script `tools/check_regex.py` walks every regex in `shared_contracts/` and asserts NFR-U0-SEC-02's anchoring + no-nested-quantifier rule.
- `redos-checker` (or equivalent) runs in CI as a second-line ReDoS lint, per Q4 honest-framing: this is a helpful tool, not a guarantee.
- `gitleaks` runs in pre-commit and CI, per NFR-U0-SEC-04.

**Rejected alternatives**:
- `flake8 + black + isort` — replaced by ruff's single-binary equivalent in 2026.
- `pyright` — comparable to mypy; mypy chosen for FastAPI ecosystem familiarity.
- Skip `tools/check_regex.py` and rely on `redos-checker` alone — declined because the NFR doc is explicit that the static checks are not the load-bearing part of the defense.

**Driven by**: NFR-U0-SEC-02 (regex), NFR-U0-SEC-04 (secrets).

**Reversibility**: Easy.

---

## 7. Build & Packaging

### TS-U0-06 — `uv` for dependency resolution + lockfile

**Decision**:
- `uv` is the tool that resolves `pyproject.toml` and produces/installs `uv.lock`.
- Local: `uv sync` updates the lockfile (deliberate); `uv sync --frozen` matches CI behaviour for parity.
- CI: `uv sync --frozen` always; never `pip install` from a range.

**Rejected alternatives**:
- Poetry — also produces a lockfile; uv is fast and well suited to lockfile-based monorepo workflows like this one (single source repo, multiple Python packages sharing a lockfile).
- pip-tools — works, but more moving parts (`requirements.in`, `requirements.txt`).
- Plain `pip` with no lockfile — non-deterministic, rejected per NFR-U0-MAINT-02.

**Driven by**: NFR-U0-MAINT-02.

**Reversibility**: Easy. The lockfile format is convertible.

### TS-U0-07 — Build backend: `hatchling`

**Decision**: `pyproject.toml` declares `[build-system].build-backend = "hatchling.build"`.

**Rejected alternatives**:
- `setuptools` — works, but more boilerplate.
- `flit` — fine, but hatchling has wider FastAPI-ecosystem alignment.
- `poetry-core` — coupled to Poetry.

**Reversibility**: Easy.

---

## 8. Distribution

### TS-U0-08 — Local-path / workspace install during dev; wheel artefact for prod

**Decision**:
- Within the monorepo, U1, U2, U3 install U0 via local path (`pyproject.toml`: `shared-contracts = { path = "../shared-contracts" }` or workspace equivalent).
- For Docker builds, U0 builds a wheel as a build step; the consumer images install the wheel from a build-context cache. No external registry (PyPI, internal index) is used.

**Rejected alternatives**:
- Publish to private PyPI — overkill for a single-repo single-deploy project.
- Git-tag installs (`pip install git+...`) — slow, no lockfile reproducibility.
- Vendoring — defeats the "single source of truth for contracts" goal.

**Driven by**: U0 unit definition (single repo, multi-package), Q10:A (release on demand — no continuous publish step).

**Reversibility**: Moderate. If a future consumer outside this repo needs U0, we'd publish wheels to a private index.

---

## 9. CI/CD

### TS-U0-09 — GitHub Actions, split into `fast` / `perf` / `nightly` / `release`

**Decision**:
- `fast.yml` — runs on every PR. Runs `uv sync --frozen`, `ruff check`, `mypy --strict`, `pytest -q tests/unit tests/property` with `HYPOTHESIS_PROFILE=ci`, and the regex lint. Required check. Budget: < 60 s on `ubuntu-latest` runners, < 30 s on a developer laptop (NFR-U0-MAINT-04).
- `perf.yml` — runs on every PR in parallel with `fast`. Runs `pytest tests/perf` (microbenchmarks + memory/tracemalloc tests) and gitleaks full-history. Required check. No hard wall-clock budget; uses cached Hypothesis DB and cached uv lockfile to keep typical runs in the 2–4 minute range.
- `nightly.yml` — scheduled, runs `pytest` with `HYPOTHESIS_PROFILE=nightly`. Advisory only — failure does not block PRs but opens an issue.
- `release.yml` — runs `tools/validate_release.py` (shape-diff against previous tag) and `tools/release.sh` (changelog check, migration-guide check on majors).

**Rejected alternatives**:
- Single `default-ci.yml` covering everything — earlier draft. Rejected because microbenchmarks, memory tests, and gitleaks full-history scan cannot all fit under a tight wall-clock budget without making the gate flaky on shared runners.
- Multiple matrix builds across Python versions — pin is single-version (TS-U0-01), so no matrix.
- A custom CI runner — unnecessary complexity for one developer.

**Driven by**: NFR-U0-MAINT-04 (split-job test budget), NFR-U0-EVO-02..03 (release gates).

**Reversibility**: Easy.

---

## 10. Tech-Stack Summary Matrix

| Concern | Choice | Constraint reference |
|---|---|---|
| Language | Python 3.12 | TS-U0-01 / NFR-U0-MAINT-01 |
| Validation | Pydantic v2 (range + lockfile) | TS-U0-02 / NFR-U0-MAINT-02 |
| Registry format | YAML via `yaml.safe_load` (PyYAML) | TS-U0-03 / NFR-U0-SEC-03 |
| Runtime deps | `pydantic`, `PyYAML` only | NFR-U0-MAINT-03 |
| Test runner | pytest + Hypothesis + pytest-benchmark | TS-U0-04 / PBT extension |
| Lint / format | ruff | TS-U0-05 |
| Type checking | mypy --strict | TS-U0-05 |
| Regex policy enforcement | `tools/check_regex.py` + `redos-checker` | TS-U0-05 / NFR-U0-SEC-02 |
| Secrets scanning | gitleaks | TS-U0-05 / NFR-U0-SEC-04 |
| Dep resolution | uv | TS-U0-06 |
| Build backend | hatchling | TS-U0-07 |
| Distribution | local-path dev, wheel-in-image for prod | TS-U0-08 |
| CI | GitHub Actions, three workflows | TS-U0-09 |

---

## 11. Open Questions (deferred to later stages)

These are decisions U0 does NOT make; they are deliberately deferred to consumer units.

- **Logging / metrics framework** — typed exceptions are U0's contribution (NFR-U0-OBS-01); the actual emitter (e.g., `structlog`, `prometheus_client`) is each consumer's choice.
- **Distributed tracing IDs** — `correlation_id` is in the contract; whether U1/U2/U3 layer OpenTelemetry on top is their decision.
- **Schema-registry-as-a-service** — U0 ships its own registry inline. If we ever externalise it, that is a future U0 major.

---

## 12. Reversibility Summary

If this whole stack had to be rebuilt from scratch tomorrow, what would block?

- **Trivially reversible**: ruff, mypy, hatchling, GitHub Actions, gitleaks, local-path install pattern.
- **Cheap to reverse, real diff**: uv → poetry, yaml → toml, pytest → unittest.
- **Expensive to reverse**: Pydantic v2 (drives BR-BASE-01..06), Python 3.12 minor pin if Python 3.X is dropped.
- **Effectively irreversible without a major bump**: the boundary classification regime itself (CP-Job / CP-Callback / CP-Public / IP-Internal). It's the contract.

The reversibility column for each TS-U0-* entry above gives the granular view; this section is the one-glance summary.
