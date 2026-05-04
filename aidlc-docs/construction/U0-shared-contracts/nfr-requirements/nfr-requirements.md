# U0 Shared Contracts — NFR Requirements

This document is the canonical non-functional specification for the U0 Shared Contracts Python library. Every requirement is testable; every requirement names its measurement point. Tech-stack decisions that flow from these NFRs live in `tech-stack-decisions.md`.

NFRs are organised by quality attribute. Each requirement has an ID (`NFR-U0-<area>-<n>`), a statement, a measurement, an acceptance threshold, and a stage gate.

---

## 1. Performance

### NFR-U0-PERF-01 — Per-payload validation latency
**Statement**: Validating any U0 cross-process model from JSON to Python object MUST complete within the documented budget on a developer laptop (M-class CPU, single core).

**Budget** (acceptance threshold: `mean + 2σ` of the per-call samples, NOT a true p99 — see Measurement):

| Model | `mean + 2σ` budget | Rationale |
|---|---|---|
| `ExtractionJob`, `MealPlanJob` | ≤ 1 ms | Small jobs; validated on every queue consume |
| `ExtractionResult` (typical: 1 recipe, ~30 ingredients) | ≤ 2 ms | Validated per worker callback |
| `MealPlanResult` (worst case: 14 days × 4 meals + 200-line shopping list) | ≤ 5 ms | The largest realistic cross-process payload |
| `RecipeDetail` | ≤ 2 ms | Public-API write path |
| `ErrorResponse` | ≤ 0.5 ms | Hot path on every error |
| Any `LabelEntry` against active registry | ≤ 0.1 ms | Called many times per recipe |

**Measurement**: A microbenchmark suite in `shared_contracts/tests/perf/test_validation_latency.py` using `pytest-benchmark`. Each model has a fixture producing a payload at the documented worst case. `pytest-benchmark` reports `mean` and `stddev` over its sample window, not a percentile distribution; the gate therefore asserts `mean + 2 * stddev <= budget`. This is a regression-detection threshold, not a true p99 — true tail latency would require either a higher sample count with explicit percentile reporting (`pytest-benchmark --histogram` + `min`/`max`/`q99`) or a different harness. If a future regression makes the gate noisy, the upgrade path is to switch to a harness that reports `q99` directly and rename the budget column accordingly; until then "mean + 2σ budget" is the accurate name.

**Stage gate**: Microbenchmark runs in U0's default CI (or in the dedicated perf job per NFR-U0-MAINT-04); failing the budget breaks the build.

### NFR-U0-PERF-02 — Validation throughput is linear in payload size
**Statement**: Validation cost MUST scale linearly (or better) with the size of the payload — no super-linear cost in `len(ingredients)`, `len(days)`, `len(items)`.

**Measurement**: A property test (`test_throughput_linearity.py`) generates payloads at several sizes (10, 50, 200 elements) and asserts the regression slope is consistent with O(n) within tolerance.

**Stage gate**: Same suite as PERF-01. A super-linear validator (typically a stray `O(n²)` due to a bad regex or repeated dict lookup) is a build-break.

---

## 2. Memory and Load

### NFR-U0-MEM-01 — `LabelRegistry` memory budget
**Statement**: The total in-memory size of all `LabelRegistry` instances loaded by a process MUST be < 2 MB.

**Measurement**: A test in `shared_contracts/tests/perf/test_registry_memory.py` uses `tracemalloc` to measure resident size after `LabelRegistry.load_all()`.

**Threshold**: 2 MB total across all dimensions.

**Stage gate**: Default CI; build-breaking.

### NFR-U0-MEM-02 — `LabelRegistry` cold-load latency
**Statement**: First-access load of all registries (file read → YAML parse → in-memory dict) MUST complete in < 100 ms on a developer laptop.

**Measurement**: `pytest-benchmark` with a fresh-process fixture (re-imports the module to defeat caching).

**Threshold**: p99 ≤ 100 ms.

**Stage gate**: Default CI.

### NFR-U0-MEM-03 — Registry lookup complexity
**Statement**: `LabelRegistry.is_known(dimension, value, version)` MUST be **O(1)** in the size of the registry — i.e., backed by a hash lookup, not a list scan. The complexity guarantee is the load-bearing part of this NFR.

**Measurement**:
- A unit test asserts the implementation uses a `dict`-keyed structure (and that adding 10× more entries does not change call cost beyond a small constant). This is a build-breaking check.
- A pytest-benchmark in the `perf` job (NFR-U0-MAINT-04) reports the actual per-call cost on the CI runner. Reported as an **advisory observation**, not a build-breaking threshold — Python microbenchmarks at the few-microsecond scale are runner-sensitive and we don't want the gate to flap.

**Soft target** (not a gate): on a developer laptop, expect ~1 µs and well under 10 µs at the per-call mean. If the perf job ever reports orders-of-magnitude regression (e.g., > 100 µs), the complexity test is failing in spirit and should be tightened.

**Stage gate**: Complexity unit test runs in `fast` CI (build-breaking). Microbenchmark runs in `perf` job (advisory).

---

## 3. Schema Evolution

### NFR-U0-EVO-01 — No backward major compatibility (Q3:A)
**Statement**: U0 does NOT support running mismatched majors across consumers. When a new U0 major is released, every consumer that imports U0 (U1, U2, U3, and U6 if it loads contracts) MUST be redeployed together. Partial rollout — where one consumer runs `2.x` and another runs `1.x` — is **not a supported state**.

**Operational implication**: The Compose stack is rebuilt and redeployed as a single unit on a U0 major bump. The runtime drift detector (BR-BASE-03 / `SCHEMA_VERSION_MISMATCH`) is a *mid-rollout safety net*, not a long-running compatibility layer — drift events between deploys are expected to be brief and to disappear once all containers have rolled.

**Stage gate**: This requirement is documented here and re-stated in U1's, U2's, and U3's NFR Requirements at their own stage gates (consumer mirror per the cross-unit enforcement principle in U0 Functional Design `domain-entities.md` Section 12). U5's deployment runbook (when written) MUST list "rebuild and redeploy all four units" as the single procedure for a U0 major bump.

### NFR-U0-EVO-02 — Major bumps require a migration guide
**Statement**: Every U0 release that bumps the major version MUST ship a migration guide at `docs/migrations/{from-major}-to-{to-major}.md` describing every shape change, every field rename/removal, and any constraint narrowing. The release is not considered ready to consume without it.

**Stage gate**: U0 release script (`tools/release.sh`) refuses to tag a major release if the corresponding migration file is missing.

### NFR-U0-EVO-03 — Minor bumps may not change shape
**Statement**: Per BR-BASE-06, a minor bump may NOT add, remove, rename, or retype any field on any cross-process model. Minor is reserved for constraint relaxations and documentation.

**Measurement**: `tools/validate_release.py` diffs the current release's JSON Schema against the previous release's JSON Schema. Any structural difference on a release marked minor or patch fails the release.

**Stage gate**: Release script.

---

## 4. Security

### NFR-U0-SEC-01 — Input-size hard caps at the U0 boundary (Q5:D)
**Statement**: Every U0 model that may receive untrusted input declares Pydantic field constraints to bound the worst-case parse cost.

**Concrete caps** (additive to U1's 1 MB FastAPI body limit):

| Field | Cap |
|---|---|
| Any `str` field carrying free-form text (e.g., `description`, `notes`, `instructions[i]`) | `max_length=4_000` |
| Any `str` field carrying an identifier (e.g., `LabelEntry.value`, `LabelEntry.dimension`, version strings) | `max_length=64` |
| `RecipeDetail.instructions` | `max_length=200` (steps) |
| `RecipeDetail.ingredients`, `Recipe.ingredients` | `max_length=200` |
| `MealPlan.days` | `max_length=14` (matches `target_days` cap) |
| `MealPlanDay.meals` | `max_length=8` (covers 4 meal slots × generous overhead) |
| `ShoppingList.items` | `max_length=500` |
| `ShoppingListItem.source_recipe_ids` | `max_length=14` |
| `PlanRequest.target_days` | `Field(ge=1, le=14)` |
| `PlanRequest.servings_per_meal` | `Field(ge=1, le=12)` |
| `PlanRequest.exclude_recipe_ids` | `max_length=200` |

**Stage gate**: Tested by `test_field_caps.py` — a generated worst-case payload at every cap validates; one element over fails. Build-breaking.

### NFR-U0-SEC-02 — ReDoS-resistant regex policy (Q4:C)
**Statement**: Every regex pattern used in a U0 validator MUST be:
1. **Anchored** with `^...$` (or `\A...\Z`).
2. **Free of nested quantifiers** — no `(.+)+`, no `(a*)*`, no quantifier targeting a character class that itself contains a quantifier.
3. Applied to a string field that has a finite `max_length` (NFR-U0-SEC-01).

**The real defense is the conjunction** — bounded input over a non-pathological pattern cannot blow up in `re`. Static checks supplement this; they are not a substitute.

**Measurement**:
1. A pre-commit hook (`tools/check_regex.py`) walks every `Field(pattern=...)`, `re.compile(...)`, and `Annotated[..., StringConstraints(pattern=...)]` in `shared_contracts/`, asserting anchoring and absence of nested quantifiers.
2. CI also runs `redos-checker` (or equivalent) over the same patterns as a second-line lint.

**Stage gate**: Pre-commit blocks commit; CI blocks merge. Build-breaking.

**Limit of the rule**: If a future U0 feature needs a regex over genuinely-unbounded input, this requirement is invalidated and Q4:B (the `regex` module with timeouts) is the right choice. The contract says: don't add such a feature without revisiting this NFR.

### NFR-U0-SEC-03 — No execution of untrusted YAML (registry hardening)
**Statement**: `LabelRegistry` files are loaded with `yaml.safe_load`. The registry directory is part of the U0 source tree, not a runtime input — it cannot be modified by an attacker without compromising the release pipeline. The `safe_load` is defence in depth.

**Stage gate**: Tested by `test_registry_loader.py` — a registry file containing a `!!python/object` tag MUST be rejected.

### NFR-U0-SEC-04 — No secrets in U0
**Statement**: U0 contains no credentials, API keys, signing keys, or other secrets. None of its models accept fields that should carry secrets (e.g., a `password` field). If a future change introduces such a field, this NFR is invalidated and the field must be redesigned (e.g., reference an out-of-band identifier).

**Stage gate**: `gitleaks` (or equivalent) runs in pre-commit and CI over the U0 directory.

---

## 5. Reliability

### NFR-U0-REL-01 — Deterministic round-trip (no silent data loss)
**Statement**: For every cross-process model `M` and every valid instance `m`, `M.model_validate_json(m.model_dump_json()) == m`. PBT-02 enforces this. Any new field added without preserving this property is a defect.

**Stage gate**: PBT-02 in default CI; build-breaking.

### NFR-U0-REL-02 — Strict drift detection (no silent acceptance)
**Statement**: Every cross-process model rejects unknown fields (`extra="forbid"`). PBT-10 verifies that no model has regressed to `extra="ignore"`.

**Stage gate**: Default CI; build-breaking.

### NFR-U0-REL-03 — Deterministic strictness on numerics and bools
**Statement**: BR-BASE-05's `Strict` annotation is present on every `int`, `float`, `bool` field of every cross-process model. PBT-11 enforces.

**Stage gate**: Default CI; build-breaking.

---

## 6. Observability

### NFR-U0-OBS-01 — Typed exceptions for inspectable events (Q6:B)
**Statement**: U0 raises typed exceptions, not bare `ValidationError`, for the events that consumers will want to count or alert on. Each exception carries structured fields (no log-string parsing required).

**Required exception types**:

| Exception | Fires when | Structured fields |
|---|---|---|
| `SchemaVersionMismatchError` | BR-BASE-03 mismatch | `expected_major: str`, `received_major: str`, `model_name: str` |
| `UnknownLabelError` | BR-VO-02 lookup failure | `dimension: str`, `value: str`, `registry_version: str` |
| `DeprecatedLabelEmittedError` | BR-REG-03 fresh emission of a deprecated label | `dimension: str`, `value: str`, `deprecated_in: str` |
| `RegistryVersionUnknownError` | BR-REG-04 unknown registry version | `dimension: str`, `requested_version: str`, `known_versions: list[str]` |
| `IngredientInvariantError` | BR-VO-01 violation | `field: str`, `reason: str`, `raw: str | None` |

All inherit from a base `SharedContractsError` for blanket catching.

**Stage gate**: A test asserts each exception is raised with the documented fields under the corresponding scenario.

**Consumer obligation** (mirrored in U1/U2/U3 NFR Requirements): for each typed exception above, the consumer unit MUST emit a counter metric `<unit>_u0_<exception_snake>_total` (e.g., `backend_u0_schema_version_mismatch_total`), and add an alert rule when the rate exceeds a documented threshold.

### NFR-U0-OBS-02 — `correlation_id` stays with the data
**Statement**: `correlation_id` is a required field on every cross-process job and callback model (already enforced by BR-JOB-03). U0 provides a helper `shared_contracts.logging.correlation_fields(model)` that extracts the structured-log keys (`correlation_id`, `job_id`, `model_name`, `schema_version`) for consumers to attach to their log emitters.

**Stage gate**: Helper exists, has a unit test, and is referenced in the consumer-mirror obligation.

---

## 7. Maintainability

### NFR-U0-MAINT-01 — Python version pin (Q7:C)
**Statement**: U0 declares `requires-python = "==3.12.*"` in `pyproject.toml`. Bumping the Python minor is a deliberate U0 release; consumers (U1, U2, U3) inherit the pin transitively.

**Stage gate**: Pin is set in `pyproject.toml`; CI matrix runs against 3.12 only.

### NFR-U0-MAINT-02 — Pydantic version policy (Q8:C)
**Statement**:
- `pyproject.toml` declares `pydantic>=2.X,<3.0` (current minor at time of this writing pinned to `>=2.X`).
- A lockfile (`uv.lock`) is committed to the repo.
- CI installs from the lockfile, NOT from the range.
- Bumping Pydantic is a deliberate PR titled `bump pydantic 2.X -> 2.Y` that regenerates the lockfile; the lockfile diff is reviewed.

**Stage gate**: CI install command uses `uv sync --frozen` (or equivalent); a release-blocking check fails if `uv.lock` is out of date relative to `pyproject.toml`.

### NFR-U0-MAINT-03 — Dependency budget (Q9:B)
**Statement**: U0's runtime dependencies (declared under `[project.dependencies]`) MUST be a subset of: `pydantic`, `PyYAML`. Adding any other runtime dep requires explicit justification in `tech-stack-decisions.md` and a deliberate ADR-style entry. Test/dev dependencies under `[project.optional-dependencies.dev]` are unbounded.

**Stage gate**: A CI test parses `pyproject.toml` and asserts the runtime-deps allowlist.

### NFR-U0-MAINT-04 — Test-suite cost (Q12:B)
**Statement**: U0's CI is split into two jobs so the inner-loop budget stays meaningful without forcing every gate into one slot.

**Job structure**:

| Job | Scope | Budget | Required for merge? |
|---|---|---|---|
| **`fast` (default CI)** | Unit tests + property tests at `ci` Hypothesis profile + ruff + mypy + regex lint | < 60 s wall-clock on `ubuntu-latest` GitHub Actions; < 30 s on a developer laptop | Yes |
| **`perf` (separate workflow)** | Microbenchmarks (NFR-U0-PERF-01..02), memory tests (NFR-U0-MEM-01..03), gitleaks full-history scan | No hard wall-clock budget; cached lockfile + cached Hypothesis database; expected ~2–4 min on `ubuntu-latest` | Yes (required check) |
| **`nightly`** | Hypothesis `nightly` profile (1000 examples) covering PBT-11 / PBT-12 corner cases | No budget | No (advisory) |

The 30-second figure is the **local-laptop target** for `fast`; the GitHub Actions runner is allowed up to 60 s for the same job to absorb runner cold-start overhead. Microbenchmarks and memory tests are deliberately moved out of `fast` because pytest-benchmark calibration alone consumes most of a 30-second budget.

**Hypothesis profiles** (configured via `hypothesis.settings.register_profile`):

| Profile | Examples | When |
|---|---|---|
| `dev` | 50 | local `pytest` (default) |
| `ci` | 100 | `fast` job |
| `nightly` | 1000 | `nightly` workflow (covers PBT-11 / PBT-12 corner cases) |

**Stage gate**: Both `fast` and `perf` are required-status checks on PRs. CI script measures wall-clock per job and fails the respective budget. Nightly regression does not block PRs but is tracked in an issue when it fires.

### NFR-U0-MAINT-05 — Release on demand (Q10:A)
**Statement**: There is no scheduled release cadence. A release is cut whenever a consumer change requires it. Every release is gated by NFR-U0-EVO-02 (migration guide on majors) and NFR-U0-EVO-03 (shape diff lint on minors/patches).

**Stage gate**: Documented in `CONTRIBUTING.md` (when written).

### NFR-U0-MAINT-06 — Changelog and migration guides (Q11:C)
**Statement**:
- `CHANGELOG.md` exists at the U0 root in "Keep a Changelog" format.
- Every release adds at least one line per change under the appropriate `Added` / `Changed` / `Deprecated` / `Removed` / `Fixed` / `Security` heading.
- Every major bump adds `docs/migrations/{from}-to-{to}.md`.
- The release script refuses to tag a release whose `CHANGELOG.md` head does not match the new version.

**Stage gate**: Release script.

---

## 8. Compliance with Project-Wide Extensions

### NFR-U0-EXT-01 — Security Baseline (enabled)
The Security Baseline extension is enabled (per `aidlc-state.md`). Applicable rules:

| Rule | U0 status |
|---|---|
| Untrusted input limits | Compliant (NFR-U0-SEC-01) |
| Input validation strictness | Compliant (BR-BASE-01..06, NFR-U0-REL-02..03) |
| Regex DoS hardening | Compliant (NFR-U0-SEC-02) |
| Safe deserialisation | Compliant (NFR-U0-SEC-03 — `yaml.safe_load`) |
| Dependency hygiene | Compliant (NFR-U0-MAINT-02..03 — lockfile + budget) |
| Secrets handling | N/A — U0 carries no secrets (NFR-U0-SEC-04) |
| Auth/authz | N/A — U0 is data-only |
| Transport security | N/A — U0 has no transport |
| Logging of secrets | N/A — no secrets to log |
| Audit logging | N/A — U0 has no runtime |

### NFR-U0-EXT-02 — Property-Based Testing (enabled, full)
Full PBT extension applies. PBT-01..PBT-12 are documented in `business-rules.md` and required to pass in default CI. Hypothesis profiles documented under NFR-U0-MAINT-04. No PBT property is N/A — every property is in scope for U0.

---

## 9. NFR Dependency Map (where each requirement lands)

A condensed view for stage gates downstream of this stage.

| NFR | Tested by | Build-breaking? | Mirrored in |
|---|---|---|---|
| PERF-01, PERF-02 | `tests/perf/` (pytest-benchmark, in `perf` job) | yes (gate is `mean + 2σ ≤ budget`, not true p99) | — |
| MEM-01, MEM-02 | `tests/perf/` (tracemalloc + benchmark, in `perf` job) | yes | — |
| MEM-03 (complexity) | `tests/unit/test_registry_complexity.py` (in `fast` job) | yes | — |
| MEM-03 (per-call cost) | `tests/perf/` (pytest-benchmark, in `perf` job) | advisory | — |
| EVO-01 | docs only | (release script enforces redeploy implication) | U1, U2, U3 NFR; U5 deployment runbook |
| EVO-02, EVO-03 | release script (`tools/validate_release.py`) | yes | — |
| SEC-01 | `tests/test_field_caps.py` | yes | U1 (FastAPI body limit) |
| SEC-02 | `tools/check_regex.py` (pre-commit) + redos-checker (CI) | yes | — |
| SEC-03 | `tests/test_registry_loader.py` | yes | — |
| SEC-04 | gitleaks | yes | — |
| REL-01..03 | PBT-02, PBT-10, PBT-11 | yes | — |
| OBS-01 | unit tests on each typed exception | yes | U1, U2, U3 metric obligations |
| OBS-02 | unit test on `correlation_fields` helper | yes | U1, U2, U3 logging adapters |
| MAINT-01..06 | `pyproject.toml` lints, lockfile check, release script | yes (where automated) | — |

---

## 10. What is NOT an NFR for U0

To preempt scope creep:

- **End-to-end latency** — owned by U1 (API), U2/U3 (workers).
- **Throughput / TPS** — same.
- **Availability / uptime** — owned by U5 (infrastructure) and U1.
- **Disaster recovery** — owned by U5.
- **Authentication / authorisation** — owned by U1 (Auth component C-01).
- **Transport security (TLS)** — owned by U5 (infra) and U4 (Nginx).
- **Storage durability** — owned by U1 (database choices) and U5 (volume strategy).
- **Frontend accessibility (WCAG)** — owned by U4.

These are listed here to make the surface of U0's NFR commitments explicit.
