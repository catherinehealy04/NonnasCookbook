# U0 Shared Contracts — NFR Requirements Plan

**Unit**: U0 Shared Contracts (`shared-contracts/`)
**Type**: Internal Python library — no runtime, no I/O, no state of its own
**Consumers**: U1 Backend API, U2 Extraction Worker, U3 Meal Plan Worker

NFR for a data-only library is genuinely thin but not zero. The interesting non-functional concerns for U0 are:

1. **Validation cost** — every cross-process payload that hits U1/U2/U3 round-trips through U0's models. Pathological cost here taxes every component.
2. **Registry memory + load behaviour** — the `LabelRegistry` (Q5:E) is loaded into every worker and the backend; size and load-time matter.
3. **Schema-evolution SLA** — how long do we promise to support a deployed major before retiring it? This ties directly to BR-BASE-06.
4. **Security posture against malicious input** — regex DoS in field validators, deeply-nested payloads, JSON bombs. U0's models are the *first thing* untrusted JSON hits in the public API.
5. **Observability hooks** — how do version mismatches and registry rejections surface in logs/metrics?
6. **Maintainability** — Python and Pydantic version policy; how aggressively do we follow new majors.
7. **Release cadence** — versioning convention is in `business-rules.md`; the *cadence* (how often we cut releases) is an NFR.
8. **Dependency policy** — U0 is pulled into three other units; every U0 dep becomes their dep too.

Each question lists options A/B/C/D/E (where useful) and a **Recommendation** calibrated for a single-contributor portfolio project that values learning value, demonstrable rigor, and low operational drag.

---

## Plan Checklist

- [x] Q1 — B (≤5 ms p99 on largest realistic payload, microbenchmark in CI)
- [x] Q2 — B (<2 MB registry / <100 ms cold load)
- [x] Q3 — A (no backward major compatibility; coordinated redeploy)
- [x] Q4 — C (stdlib re + max_length + anchored, no nested quantifiers, pre-commit lint)
- [x] Q5 — D (FastAPI body cap in U1 + per-field caps in U0)
- [x] Q6 — B (typed exceptions; consumers metricise per their own NFR)
- [x] Q7 — C (Python ==3.12.*)
- [x] Q8 — C (range in pyproject.toml + committed lockfile, deliberate bumps)
- [x] Q9 — B (≤2 runtime deps: pydantic + PyYAML)
- [x] Q10 — A (release on demand)
- [x] Q11 — C (CHANGELOG.md + per-major migration guides)
- [x] Q12 — B (default CI <30s; Hypothesis profiles dev/ci/nightly)
- [x] No ambiguities → generate NFR artefacts
- [ ] User approval received

---

## Q1 — Validation latency targets

Every cross-process payload validates through a U0 model. What's the per-payload latency SLA, and how do we measure it?

- **A.** No SLA; trust Pydantic v2 defaults; fix it if a real consumer complains.
- **B.** Soft target: validation of the largest realistic payload (`MealPlanResult` with 14 days × 4 meals + 200-line shopping list) under 5 ms p99 on a developer laptop. Measured by a microbenchmark in CI that fails over budget.
- **C.** Hard target: 1 ms p99 for any single model validation. Allocate budget per model and enforce per-model.
- **D.** No microbenchmark; rely on U1's end-to-end performance tests to surface regressions.

**Recommendation**: **B** — concrete enough to catch regressions (a bad regex validator is 100×, not 2×), generous enough to not optimise for cycles that don't matter at this scale. Microbenchmark goes in `shared_contracts/tests/perf/` and runs in default CI; failing the budget is a build-break.

[Answer]: B (recommended)

---

## Q2 — `LabelRegistry` memory and load-time

The registry loads at process start and stays cached for the lifetime of the process (BR-REG-01). What are the budgets?

- **A.** No budget; registries grow as needed.
- **B.** Memory: < 2 MB total across all registries. Load time: < 100 ms cold (file → parsed dict) on a developer laptop. Both checked by a CI test.
- **C.** Memory: < 500 KB. Load time: < 20 ms cold. Aggressive — forces compact YAML and probably deferred parsing.
- **D.** No memory budget; load-time budget < 200 ms (so worker startup isn't dominated by registry parsing).

**Recommendation**: **B** — comfortable headroom for several hundred labels per dimension, fast enough that worker startup isn't measurably affected, tight enough that a typo registry-of-500MB never ships. The 100 ms cold budget is also the rough budget below which "lazy load" becomes a misoptimisation.

[Answer]: B (recommended)

---

## Q3 — Schema-evolution support window

When U0 cuts `2.0.0`, how long do we keep validating `1.x` payloads (i.e., how long can an old worker keep running while the rest of the system has moved on)?

**Restated to be explicit about what each option means operationally**:

- **A.** **No backward major compatibility.** A new U0 major requires a coordinated redeploy of every consumer (U1, U2, U3). After `2.0.0` ships and the consumers have upgraded, any `1.x` payload they receive is rejected by BR-BASE-03 (`SCHEMA_VERSION_MISMATCH`). Drift detection still works — it just means every drift event during a major rollout is fatal until the rollout completes.
- **B.** **One major back.** U0 ships a single Python package that *internally* defines both major versions. Consumers' validators accept either major and project both onto a single in-process model. Cut over by a flag flip. Old major emits deprecation warnings.
- **C.** **Two majors back.** Same as B, but two old majors at a time.
- **D.** **Time-based.** Support every major for 90 days after its successor ships.
- **E.** **None, but `compat-shim`.** New major drops old, and a separate package re-publishes the old major for consumers that need a transitional read path.

**Recommendation**: **A** — and called by its accurate name. For a single-contributor portfolio project with one production deploy and one developer, there is no scenario where workers and backend run different U0 majors *intentionally*. The right operational model is: bump major in U0 → rebuild U1, U2, U3 images → redeploy the Compose stack as a single unit. The drift detector (BR-BASE-03) is then a *mid-rollout safety net*, not a long-running compatibility layer. If the project ever grows to multi-tenant or independently deployed consumers, revisit this with B.

*Implication captured explicitly in `nfr-requirements.md`*: "All four runtime units (U1, U2, U3, U6 if it loads contracts) MUST be redeployed together when U0 majors. Compose stack rebuilds and redeploys as a single unit; partial rollout is not a supported state."

[Answer]: A (recommended)

---

## Q4 — Regex DoS hardening

Several validators (e.g., BR-VO-02 `LabelEntry.dimension`/`value`, registry kebab-case checks, version-string format) use regex. Untrusted input arrives at the public REST API. How do we defend against ReDoS?

- **A.** Use Python `re` with anchored, non-backtracking patterns; require all patterns in U0 to pass a static-analysis check (e.g., `redos-checker` in pre-commit).
- **B.** Use the third-party `regex` module which supports a `timeout` parameter on every match.
- **C.** Stdlib `re` only, but constrain inputs and patterns: every regex-validated string field has a Pydantic `max_length` constraint; every pattern must be **anchored** (`^...$`) and contain **no nested quantifiers** (a pre-commit lint enforces both); no quantifier targets a character class containing another quantifier.
- **D.** No specific hardening; rely on input size limits (Q5) and Pydantic's existing protections.

**Recommendation**: **C** — and being honest about what's doing the actual work: **the real defense is `max_length` + simple anchored patterns**. A bounded input over a non-pathological pattern can't blow up regardless of regex engine. The pre-commit lint and any `redos-checker` tool are *helpful* — they catch obvious mistakes during review — but they are not a guarantee, and the NFR doc should not present them as one. Option B (`regex` module with timeouts) is genuinely stronger if we ever introduce a pattern that has to handle long input, but for U0's current pattern set (kebab-case, SemVer, lowercase identifiers) bounded input + simple anchored patterns is sufficient and avoids a third-party dep.

[Answer]: C (recommended)

---

## Q5 — Input-size limits at the U0 boundary

Public-API validation runs the request body through a U0 Pydantic model. Without limits, a malicious client could submit a 100 MB JSON document, or a deeply-nested structure that blows the parser. Where do we set the limits?

- **A.** No limits in U0; rely on FastAPI's request-size middleware and Nginx body-size limits in U1/U4.
- **B.** Hard caps in U0 model definitions: max list lengths on every list field, max string length on every str field, no field deeper than 5 levels of nesting.
- **C.** Soft caps via Pydantic field constraints + a U0 `MAX_PAYLOAD_BYTES` constant that consumers SHOULD enforce at the framework layer.
- **D.** Both A and C: framework-level limits in U1 + per-field length caps in U0 schemas.

**Recommendation**: **D** — defence in depth. U1 caps the raw bytes before parse; U0 caps individual field/list sizes after parse. Documented `MAX_PAYLOAD_BYTES = 1 MB` for the public API; per-field caps tuned to plausible recipe sizes (e.g., `instructions: list[str]` with `max_length=200`, each step `max_length=2_000`).

[Answer]: D (recommended)

---

## Q6 — Observability of version mismatches and registry rejections

When BR-BASE-03 (major mismatch) or BR-REG-04 (unknown registry version) fires, how do we know? U0 itself doesn't emit logs or metrics — but it can shape what consumers can emit.

- **A.** U0 raises plain `ValidationError`; consumers decide how to log.
- **B.** U0 raises typed exceptions (`SchemaVersionMismatchError`, `UnknownLabelError`, `DeprecatedLabelEmittedError`) that carry structured fields (`expected_major`, `received_major`, `dimension`, `value`); consumers catch and log/metricise per their own rules. Each consumer unit's stage gate requires a metric for each of these.
- **C.** U0 ships its own logger that emits structured events; consumers configure where the logger writes.
- **D.** Both A and a JSON Schema documenting the exception types in `business-rules.md` for consumers to reference.

**Recommendation**: **B** — typed exceptions are the cheapest way to make these events observable across three different consumers without forcing a logging stack into U0. Each consumer's own NFR plan will then say "every U0 typed exception above translates into a counter metric `<unit>_u0_<exc_name>_total`".

[Answer]: B (recommended)

---

## Q7 — Python language version pin

U0 will be installed by U1, U2, U3. The pin propagates.

- **A.** `>=3.11,<4.0` — broadest range that supports modern type syntax.
- **B.** `>=3.12,<4.0` — current stable in 2026, slightly newer typing features.
- **C.** `==3.12.*` — pin to a specific minor; bump deliberately.
- **D.** `>=3.13,<4.0` — bleeding edge.

**Recommendation**: **C** — single-version pin makes Docker images deterministic, eliminates "works on my laptop" between Python minors, and makes the upgrade path an explicit decision. 3.12 is mature and broadly supported in 2026.

[Answer]: C (recommended)

---

## Q8 — Pydantic update cadence and reproducibility

Pydantic v2 minors come out every 4–8 weeks. Two distinct concerns: **what version range we declare in `pyproject.toml`** (i.e., what consumers can install) and **what version actually gets installed** at build time (reproducibility). They have to be answered together — a permissive range without a lockfile means every fresh install can pick a different minor.

- **A.** Track `latest` in `pyproject.toml`; no lockfile.
- **B.** Range `pydantic>=2.X,<3.0` in `pyproject.toml`; **no lockfile**. Each fresh install picks whatever minor is current. (Risk: not actually deterministic.)
- **C.** Range `pydantic>=2.X,<3.0` in `pyproject.toml` **+ a lockfile** (`uv.lock` or `poetry.lock`) committed to the repo. CI installs from the lockfile, not the range. Lockfile is regenerated as a deliberate PR ("bump pydantic 2.X → 2.Y") with the upgrade visible in the diff.
- **D.** Exact pin in `pyproject.toml` (`pydantic==2.X.Y`); no lockfile needed (the pin IS the lock); upgrade is a `pyproject.toml` edit reviewed in PR.
- **E.** Same as C, but bump on a fixed quarterly cadence rather than on demand.

**Recommendation**: **C** — declared range allows a downstream consumer (none today, but the package is structured as if it might have one) to install a compatible minor; the lockfile makes the *actual* installed version deterministic across CI, dev, and production. The earlier draft of Q8 said "B" alone, which the user correctly flagged: a range without a lockfile is not reproducible. If we don't want a lockfile (some single-file projects don't), then **D** (exact pin) is the honest alternative — pick C or D, not B.

Same policy applies to PyYAML and any other runtime dep added under Q9: lockfile entry pinned, range declared in `pyproject.toml`.

[Answer]: C (recommended)

---

## Q9 — Dependency budget

Every dep U0 carries becomes a dep of every consumer. What's the budget for *runtime* dependencies (excluding `pydantic`)?

- **A.** Zero non-stdlib deps beyond Pydantic. Registry parsing uses `tomllib` from stdlib.
- **B.** ≤ 2 deps. `PyYAML` for registry files (since YAML is more author-friendly than TOML for label lists with comments).
- **C.** No cap; pull whatever helps.
- **D.** ≤ 5 deps; document each with rationale in `tech-stack-decisions.md`.

**Recommendation**: **B** — keeps the surface area tiny; adds exactly one dep (`PyYAML`) for the one thing where it's clearly the right tool. Test/dev deps are unbounded; runtime deps are budgeted.

[Answer]: B (recommended)

---

## Q10 — Release cadence

How often do we cut a U0 version?

- **A.** On demand — release when a consumer needs a change.
- **B.** Calendar: every two weeks (sprint cadence).
- **C.** On every merge to `main` (continuous).
- **D.** Both A and C: every merge becomes a `0.0.N` dev release; deliberate `X.Y.Z` releases are tagged on demand.

**Recommendation**: **A** — we have one developer; release on demand keeps overhead at zero. Each release goes through `tools/validate_registry.py` and the BR-BASE-06 minor/major check, regardless of cadence.

[Answer]: A (recommended)

---

## Q11 — Documentation and changelog burden

What does a U0 release require by way of docs?

- **A.** None — `git log` is the changelog.
- **B.** A `CHANGELOG.md` file with one line per release in the standard "Keep a Changelog" format. Updates required by the release script.
- **C.** B + a per-major migration guide in `docs/migrations/{from-major}-to-{to-major}.md` for any major bump.
- **D.** Full docs site (Sphinx / mkdocs).

**Recommendation**: **C** — `CHANGELOG.md` is mandatory for a versioned contract package, and major migrations need a migration guide because BR-BASE-06 says majors are breaking. No need for Sphinx; the markdown files are enough.

[Answer]: C (recommended)

---

## Q12 — Test-suite cost budget

PBT-01..PBT-12 all live in U0's CI. Hypothesis can be slow if not bounded.

- **A.** No budget; let property tests run until satisfied.
- **B.** U0 default-CI suite (unit + PBT) completes under 30 seconds on a developer laptop. Hypothesis tests cap at 100 examples per property; profiles `dev` (50 examples), `ci` (100 examples), `nightly` (1000 examples) configured via `hypothesis.settings`.
- **C.** Under 10 seconds; aggressive Hypothesis caps.
- **D.** Under 60 seconds; generous.

**Recommendation**: **B** — keeps the inner-loop fast (you'll run U0 tests dozens of times a day during early dev), surfaces real bugs in the `nightly` profile, and the explicit profiles document the trade-off.

[Answer]: B (recommended)

---

## Notes

- All answers feed `nfr-requirements.md` (the canonical NFR document for U0) and `tech-stack-decisions.md` (Python version, Pydantic version, PyYAML, regex policy, test settings).
- Security NFRs that span U0 + U1 (e.g., FastAPI body-size middleware in Q5) will be re-stated in U1's NFR Requirements at its own stage gate; this is consistent with the cross-unit enforcement principle established in U0 Functional Design (`domain-entities.md` Section 12).
- Performance NFRs that depend on real workloads (e.g., end-to-end extraction latency) belong to U2; U0's perf NFRs cover only the validation cost component.
