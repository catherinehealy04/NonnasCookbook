# U0 Shared Contracts — NFR Design Patterns

This document records the design patterns U0 uses to satisfy its NFR commitments. Each pattern is named, its driving NFR(s) and BR(s) are listed, the implementation skeleton is sketched, and the failure mode it prevents is called out. Companion document: `logical-components.md`, which carries the package layout that hosts these patterns.

NFR Design for a data-only library is mostly about **type discipline and module organisation**, not about runtime infrastructure. There are no circuit breakers, retries, or bulkheads here — those belong to the consumers (U1/U2/U3). What U0 owns is **the shape of the contract surface and the mechanisms that make the contract self-enforcing.**

Pattern IDs use `DP-U0-<area>-<n>` (Design Pattern, U0).

---

## 1. Boundary-Tagged Base Classes (Q4:D)

**ID**: DP-U0-CFG-01
**Drives**: NFR-U0-PERF-01..02 (consistent strict regime), NFR-U0-REL-01..03 (typed/closed surface), BR-BASE-01..06, BR-PUB-01..04, PBT-12.

### Pattern

Every concrete model in U0 inherits one of two boundary base classes. The base class encodes the boundary's `model_config` AND publishes a class-level marker that property tests can introspect.

```python
# shared_contracts/_internal/base_models.py
from enum import StrEnum
from typing import ClassVar
from pydantic import BaseModel, ConfigDict

class BoundaryKind(StrEnum):
    CP_QUEUE     = "CP-Queue"
    CP_CALLBACK  = "CP-Callback"
    CP_PUBLIC    = "CP-Public"
    IP_INTERNAL  = "IP-Internal"

class CrossProcessModel(BaseModel):
    """Base for CP-Queue and CP-Callback payloads (Python-to-Python)."""
    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        populate_by_name=False,
        # snake_case on the wire; no aliases
    )
    _BOUNDARY: ClassVar[BoundaryKind]   # set by subclass

class PublicAPIModel(BaseModel):
    """Base for CP-Public REST payloads (camelCase on wire, snake_case in Python)."""
    model_config = ConfigDict(
        extra="forbid",
        populate_by_name=True,
        alias_generator=lambda f: _to_camel(f),
    )
    _BOUNDARY: ClassVar[BoundaryKind] = BoundaryKind.CP_PUBLIC

class CorrelatableMixin:
    """Mixin for cross-process models carrying correlation_id (BR-JOB-03)."""
    def correlation_fields(self) -> dict[str, str]:
        return correlation_fields(self)   # see DP-U0-OBS-01
```

Concrete models declare the boundary they sit on:

```python
class ExtractionJob(CrossProcessModel, CorrelatableMixin):
    _BOUNDARY = BoundaryKind.CP_QUEUE
    ...

class MealPlanResult(CrossProcessModel, CorrelatableMixin):
    _BOUNDARY = BoundaryKind.CP_CALLBACK
    ...

class RecipeDetail(PublicAPIModel):
    # _BOUNDARY inherited (CP_PUBLIC)
    ...
```

### What this prevents

- Drift between models: a contributor adding a new cross-process model can't forget `extra=forbid` because they'd have to type out the whole `model_config` themselves to escape the base class.
- Boundary leakage: PBT-12 iterates `BaseModel.__subclasses__()` and asserts each model's serialised JSON keys obey the convention for its `_BOUNDARY` (snake_case for CP-Queue / CP-Callback / IP-Internal; camelCase for CP-Public). Boundary classification is now machine-checked.

### Stage gate

PBT-12 runs in `fast` CI; failure is build-breaking.

---

## 2. Frozen-Snapshot Registry (Q2:C, Q3:A)

**ID**: DP-U0-REG-01
**Drives**: NFR-U0-MEM-01..03, NFR-U0-SEC-03, BR-REG-01..04.

### Pattern

The registry is loaded eagerly at module import, parsed into immutable per-(dimension, version) snapshots, and exposed through an O(1) lookup API. Any parse failure halts import — failure is loud and early.

```python
# shared_contracts/registry/snapshot.py
from dataclasses import dataclass
from typing import Mapping

@dataclass(frozen=True, slots=True)
class RegistrySnapshot:
    dimension: str
    version: str
    active: frozenset[str]                   # known + non-deprecated
    deprecated: frozenset[str]               # known but emit-banned (BR-REG-03)
    deprecation_reasons: Mapping[str, str]   # value → human reason
    replacement_for: Mapping[str, str]       # deprecated value → recommended live value
    sha256: str                              # of source YAML, for OBS

# shared_contracts/registry/loader.py
@dataclass(frozen=True, slots=True)
class LabelRegistry:
    _snapshots: Mapping[tuple[str, str], RegistrySnapshot]
    _active_versions: Mapping[str, str]      # dimension → currently active version

    def is_known(self, dimension: str, value: str, version: str) -> bool:
        snap = self._snapshots.get((dimension, version))
        return snap is not None and (value in snap.active or value in snap.deprecated)

    def is_deprecated(self, dimension: str, value: str, version: str) -> bool: ...
    def replacement_for(self, dimension: str, value: str, version: str) -> str | None: ...

REGISTRY: LabelRegistry = _load_at_import()  # eager
```

### What this prevents

- **Late-surfaced parse failures**: a malformed registry YAML crashes `import shared_contracts` at consumer process start, not on the first request. Aligns with NFR-U0-MEM-02's "100 ms cold load" budget framing.
- **Mutable state drift**: `RegistrySnapshot` and `LabelRegistry` are `frozen=True`; nothing in U0 (or any consumer) can mutate the registry after load. BR-REG-01 enforced at the type level.
- **Tampering invisibility (NFR-U0-SEC-03)**: `RegistrySnapshot.sha256` is computed at load time; a unit test asserts the sha matches the file content checked into the repo. Any out-of-repo override is detectable.
- **Silent O(n) lookup regressions**: `is_known` is a `dict.get` + `in frozenset` — both O(1). A complexity unit test (NFR-U0-MEM-03) asserts that adding 10× more entries does not change call cost beyond a small constant.

### Stage gate

- Complexity unit test: `fast` CI, build-breaking.
- Per-call benchmark: `perf` job, advisory only (per the revision applied at NFR Requirements stage).

---

## 3. Taxonomic Exception Hierarchy (Q5:C)

**ID**: DP-U0-ERR-01
**Drives**: NFR-U0-REL-01..03, NFR-U0-OBS-01, BR-ERR-01..02.

### Pattern

A single root `U0Error` with three intermediate categories; concrete exceptions inherit two levels deep. **Deliberately does not inherit from `pydantic.ValidationError`** — keeps U0 errors out of FastAPI's default `RequestValidationError` handler so they route through U1's shared-`ErrorResponse` handler.

```text
Exception
└── U0Error                          (root; carries .code: ErrorCode, .to_log_fields())
    ├── SchemaError
    │   ├── SchemaVersionMismatchError       (BR-BASE-03; expected_major/received_major)
    │   ├── SchemaEnvelopeMissingError       (BR-BASE-01)
    │   └── SchemaCompatibilityError         (BR-BASE-06; minor/major rules)
    ├── RegistryError
    │   ├── UnknownLabelError                (BR-REG-04; dimension/value)
    │   ├── DeprecatedLabelEmittedError      (BR-REG-03; producer-side)
    │   └── UnknownRegistryVersionError      (BR-REG-04)
    └── ContractValidationError              (BR-VO-*, BR-CB-*, boundary-strictness)
```

### What this prevents

- **Mixed error shapes on the wire**: U1 catches `U0Error` and `pydantic.ValidationError` separately; both translate into the shared `ErrorResponse` per BR-PUB-04. If U0 errors inherited from `ValidationError`, FastAPI would intercept them with the wrong handler.
- **Loss of structured fields when caught generically**: every concrete exception attaches its own typed attributes (e.g., `expected_major: int`, `received_major: int`). The `to_log_fields()` helper (DP-U0-OBS-02) reflects them out for structured logs.

### Stage gate

Unit tests on each typed exception (NFR-U0-OBS-01); `fast` CI.

### Cross-unit obligation

U1's `RequestValidationError` handler MUST translate Pydantic's `ValidationError` into the shared `ErrorResponse` independently — it cannot rely on U0's exception base class doing the work. (Recorded in `domain-entities.md` Section 12.)

---

## 4. StrEnum Closed-Set Codes (Q6:B, revised)

**ID**: DP-U0-ERR-02
**Drives**: NFR-U0-REL-01..03, BR-ERR-01.

### Pattern

`ErrorCode` is a `StrEnum`. It's the field type of `ErrorResponse.code`, the raise-site argument of every `U0Error.__init__`, and the iteration target for any consumer that wants the full known set.

```python
# shared_contracts/errors/codes.py
from enum import StrEnum

class ErrorCode(StrEnum):
    SCHEMA_VERSION_MISMATCH    = "SCHEMA_VERSION_MISMATCH"
    SCHEMA_ENVELOPE_MISSING    = "SCHEMA_ENVELOPE_MISSING"
    UNKNOWN_LABEL              = "UNKNOWN_LABEL"
    DEPRECATED_LABEL_EMITTED   = "DEPRECATED_LABEL_EMITTED"
    UNKNOWN_REGISTRY_VERSION   = "UNKNOWN_REGISTRY_VERSION"
    CONTRACT_VALIDATION        = "CONTRACT_VALIDATION"
    # ...

# shared_contracts/errors/response.py
class ErrorResponse(PublicAPIModel):
    code: ErrorCode
    message: str
    request_id: str                       # echoed from X-Request-ID header (set by U1 middleware)
    details: dict[str, Any] | None = None # may carry correlation_id when the failure relates to a job
```

**Why `request_id`, not `correlation_id`**: `ErrorResponse` is a CP-Public DTO returned from U1's HTTP endpoints. Many public requests (e.g., `GET /recipes/{id}`) have no associated job and therefore no `correlation_id`. The HTTP-level identifier is `request_id` (the value U1's request-id middleware echoes from `X-Request-ID`, mandated by BR-ERR-03 and consistent with U0 functional design `domain-entities.md` Section 10). When the failure relates to an in-flight job (e.g., a validation error on `POST /recipes/{id}/approve` while an extraction is still running), U1 SHOULD include the `correlation_id` inside `details` — but it lives there as optional structured context, not as a top-level required field.

### What this prevents

- **Typo-introduced codes**: every raise site uses `ErrorCode.X`; an unknown identifier is a static error.
- **Silent enum drift**: Pydantic v2's `StrEnum` validation rejects inbound `ErrorResponse.code` values not in the enum. JSON Schema generation includes `enum: [...]`, so OpenAPI consumers see the full closed set.
- **Duplicate-representation drift**: a previous draft proposed StrEnum + a generated `Literal`; that was over-engineered. Pydantic handles StrEnum's validation, serialisation, and schema cleanly without a parallel representation. (Reviewer correction documented at NFR Design plan stage.)

### Stage gate

Unit test asserts `ErrorResponse.model_json_schema()` includes the full `ErrorCode` enum. `fast` CI.

---

## 5. Bounded Regex Patterns (Q7:C)

**ID**: DP-U0-SEC-01
**Drives**: NFR-U0-SEC-02, BR-VO-02, BR-REG-* (kebab-case constraints).

### Pattern

All regex patterns used anywhere in U0 live in one module, compiled once at import. A `BoundedPattern` helper couples each pattern to a mandatory `max_length` so the lint can verify "every regex-validated field has a length cap".

```python
# shared_contracts/_internal/patterns.py
import re
from dataclasses import dataclass

@dataclass(frozen=True, slots=True)
class BoundedPattern:
    pattern: re.Pattern[str]
    max_length: int

    def validate(self, value: str) -> str:
        if len(value) > self.max_length:
            raise ContractValidationError(...)
        if not self.pattern.match(value):
            raise ContractValidationError(...)
        return value

# Patterns are anchored, no nested quantifiers, simple character classes.
KEBAB_CASE       = BoundedPattern(re.compile(r"^[a-z][a-z0-9-]{0,62}[a-z0-9]$"), max_length=64)
SEMVER           = BoundedPattern(re.compile(r"^\d+\.\d+\.\d+$"), max_length=32)
LABEL_VALUE      = BoundedPattern(re.compile(r"^[a-z][a-z0-9-]*$"), max_length=64)
```

### What this prevents

- **ReDoS via unbounded input**: `BoundedPattern.validate` rejects oversize input *before* invoking the regex engine. Combined with anchored, simple patterns, super-linear backtracking is impossible.
- **Pattern drift across files**: there is exactly one place to look for the regex inventory. The pre-commit `tools/check_regex.py` walks `_internal/patterns.py` (only) and asserts: anchored, no nested quantifiers, no quantifier targeting a quantified class.
- **Field-cap forgetting**: `BoundedPattern` cannot be constructed without a `max_length`. The constructor enforces NFR-U0-SEC-02's "real defense is `max_length` + simple anchored patterns" mechanically.

### Stage gate

`tools/check_regex.py` runs in `fast` CI; `redos-checker` runs in `perf` CI.

---

## 6. Central Caps with Public Boundary Export (Q8:C)

**ID**: DP-U0-SEC-02
**Drives**: NFR-U0-SEC-01, BR-VO-*, BR-PUB-*.

### Pattern

All field-size caps live in one module. The body-size cap (`MAX_PAYLOAD_BYTES`) is re-exported from the package root so U1's FastAPI middleware reads the same constant U0 enforces.

```python
# shared_contracts/_internal/caps.py
MAX_PAYLOAD_BYTES       = 1_048_576    # 1 MB; U1 FastAPI middleware reads this
IDENTIFIER_MAX          = 64           # kebab-case identifiers, label values, etc.
TITLE_MAX               = 256
INSTRUCTION_STEP_MAX    = 2_000        # per step
INSTRUCTION_LIST_MAX    = 200          # number of steps
INGREDIENT_LIST_MAX     = 100
SHOPPING_LIST_MAX       = 500

# shared_contracts/__init__.py (curated public surface)
from shared_contracts._internal.caps import MAX_PAYLOAD_BYTES
__all__ = (..., "MAX_PAYLOAD_BYTES", ...)
```

### What this prevents

- **Cap drift between U0 and U1**: U1's body-size middleware can't develop its own opinion on `MAX_PAYLOAD_BYTES`; both ends share the constant. A future U0 change propagates to U1's behaviour automatically when U1 rebuilds against the new U0.
- **Magic numbers in field declarations**: every `Field(max_length=...)` references a named constant from `_internal/caps.py`, so changing a budget is a one-line edit with grep visibility.

### Cross-unit obligation

U1's middleware MUST import `MAX_PAYLOAD_BYTES` from `shared_contracts` (no local override). Mirrored in `domain-entities.md` Section 12.

---

## 7. Symmetric Correlation / Error-Context Helpers (Q9a:C, Q9b:C)

**IDs**: DP-U0-OBS-01 (`correlation_fields`), DP-U0-OBS-02 (`error_context` / `to_log_fields`)
**Drives**: NFR-U0-OBS-01..02.

### Pattern

Two helpers, parallel shape: one extracts identity context from a cross-process model; the other extracts error context from a `U0Error`. Each is exposed as both a free function and a method, so call sites can pick the form that reads cleanest.

```python
# shared_contracts/logging.py
def correlation_fields(model: BaseModel) -> dict[str, Any]:
    """Identity context from a cross-process model. NFR-U0-OBS-02."""
    if not hasattr(model, "correlation_id"):
        raise TypeError(f"{type(model).__name__} is not a cross-process model")
    envelope = getattr(model, "schema_version", None)  # version envelope (BR-BASE-01)
    return {
        "correlation_id": str(model.correlation_id),
        "job_id":         str(getattr(model, "job_id", "")),
        "model_name":     type(model).__name__,
        "schema_version": str(envelope) if envelope else "",
    }

def error_context(exc: U0Error) -> dict[str, Any]:
    """Error context from a U0 typed exception. NFR-U0-OBS-01."""
    base = {"error_code": exc.code.value, "error_type": type(exc).__name__}
    return {**base, **exc._extra_log_fields()}   # subclass overrides _extra_log_fields

# Methods on the bases
class CorrelatableMixin:
    def correlation_fields(self) -> dict[str, Any]: return correlation_fields(self)

class U0Error(Exception):
    code: ErrorCode
    def to_log_fields(self) -> dict[str, Any]: return error_context(self)
    def _extra_log_fields(self) -> dict[str, Any]: return {}
```

### Composition

```python
except SchemaVersionMismatchError as exc:
    logger.warning(
        "schema version mismatch",
        extra={**job.correlation_fields(), **exc.to_log_fields()},
    )
```

### What this prevents

- **Inconsistent log keys across consumers**: U1, U2, U3 all emit identical keys for the same exception class because the dict comes from U0, not from each consumer's local logger boilerplate. Cross-service correlation queries actually work.
- **Conflation of identity and error context**: the first draft of NFR Design merged the two helpers and was caught by review. The split makes the typing honest — `correlation_fields(model)` doesn't accept exceptions, `error_context(exc)` doesn't accept models.

### Stage gate

Unit test on `correlation_fields` (NFR-U0-OBS-02); unit tests on each typed exception's `_extra_log_fields` (NFR-U0-OBS-01). `fast` CI.

---

## 8. Fast-Path JSON Parse Helper + PBT-13 (Q10:D)

**ID**: DP-U0-PERF-01
**Drives**: NFR-U0-PERF-01..02, NFR-U0-REL-01..03 (consistent error wrapping).

### Pattern

Consumers parse cross-process JSON exclusively through `parse_json[T]`, which uses Pydantic v2's native `model_validate_json` (the C-extension fast path) and translates `pydantic.ValidationError` into `ContractValidationError` so failures land on the shared error shape.

```python
# shared_contracts/parse.py
from typing import TypeVar
T = TypeVar("T", bound=BaseModel)

def parse_json(raw: bytes | str, cls: type[T]) -> T:
    """Single fast path from JSON bytes to U0 model. PBT-13 enforces this."""
    try:
        return cls.model_validate_json(raw)
    except ValidationError as exc:
        raise ContractValidationError.from_pydantic(exc, cls=cls) from exc
```

### PBT-13 (new property — correctness only)

> *For every cross-process model `M` (every subclass of `CrossProcessModel`): for any Hypothesis-generated valid instance `m`, `parse_json(m.model_dump_json(), M)` returns a model equal to `m`.*

PBT-13 is a **correctness property only** — it asserts the fast path is semantically equivalent to "build a model, dump to JSON, parse back" under Hypothesis pressure across every cross-process model in U0. It does **not** make timing assertions. Hypothesis tests are CPU-shared and run with shrinking, statistics collection, and example-database I/O; mixing wall-clock budgets into a Hypothesis property creates false-positive flakes that obscure the real failure mode (a regression in *behaviour*).

### Performance enforcement is separate

The PERF-01 budgets (`mean + 2σ ≤ budget`) are enforced by `tests/perf/test_validation_latency.py` using `pytest-benchmark` with fixture-driven worst-case payloads — outside Hypothesis, with stable inputs and statistically-meaningful sample windows. That test is the timing gate; PBT-13 is the correctness gate. Two complementary tests, two clean failure modes:

- PBT-13 fails → fast path dropped or mangled a field; behaviour bug.
- PERF-01 benchmark fails → fast path correct but slow; performance regression.

Earlier draft conflated the two by adding a wall-clock assertion inside the Hypothesis property (caught at this revision). Corrected.

### What this prevents

- **Slow-path leakage**: a consumer who calls `Model.model_validate(json.loads(raw))` instead of the fast path bypasses the PERF-01 budget. PBT-13 makes the fast path a tested invariant rather than a doc convention.
- **Multiple error shapes for the same failure**: every consumer that goes through `parse_json` gets `ContractValidationError`, never a raw `pydantic.ValidationError`.

### Stage gate

PBT-13 (correctness, Hypothesis-driven) runs in **`fast` CI** at `tests/property/test_pbt_13_fast_path.py`. The PERF-01 wall-clock benchmark runs in **`perf` CI** at `tests/perf/test_validation_latency.py`. They cover different failure modes and never share a test process. Unit tests on `ContractValidationError.from_pydantic` round-trip in `fast` CI.

### Cross-unit obligation

U1, U2, U3 SHOULD use `parse_json` for cross-process JSON inputs. Mirrored in `domain-entities.md` Section 12.

---

## 9. Shared Test Strategies (Q11:C)

**ID**: DP-U0-TEST-01
**Drives**: NFR-U0-MAINT-04, PBT extension Full.

### Pattern

Hypothesis strategies for every U0 model live under a published `shared_contracts.testing.strategies` namespace. U0's own property tests use them; U1/U2/U3 import them in their own tests. The strategies live under a `[project.optional-dependencies.testing]` extras so production installs (`pip install shared_contracts`) don't pull `hypothesis`.

```python
# shared_contracts/testing/strategies.py
import hypothesis.strategies as st
from shared_contracts.jobs import ExtractionJob, MealPlanJob
from shared_contracts.callbacks import ExtractionResult, MealPlanResult
from shared_contracts.public import RecipeDetail, MealPlan

def correlation_id_strategy(): return st.uuids().map(str)
def kebab_case_strategy(max_length: int = 64): ...
def label_entry_strategy(dimension: str | None = None, version: str = "1.0.0"): ...
def extraction_job_strategy(): ...
def meal_plan_result_strategy(days: int = 14, slots: int = 4): ...
# ...
```

### Why published, not internal

A consumer test that needs a realistic `ExtractionJob` (e.g., U1 testing its `/internal/extraction/result` handler) would otherwise re-write the strategy and inevitably drift. Publishing them once means every consumer's tests stay in sync with U0's invariants for free, and any U0 change to a model's invariants can flush every consumer's test failures the same day.

### What this prevents

- **Test-data drift across units**: PBT-12 and PBT-13 (and friends) all run against the same generators in U0; U1's unit tests then use the same generators to build payloads, so U1 can't accidentally test against an ExtractionJob shape U0 no longer produces.
- **Hypothesis as a runtime dep**: extras-only installation keeps production wheels lean. NFR-U0-MAINT-03 (≤ 2 runtime deps) is preserved.

### Cross-unit obligation

Recommended (not required) that U1/U2/U3 import from `shared_contracts.testing.strategies` rather than rolling their own. Mirrored in `domain-entities.md` Section 12.

---

## 10. Templated Migration Guide (Q12:C)

**ID**: DP-U0-EVO-01
**Drives**: NFR-U0-EVO-02, NFR-U0-MAINT-06.

### Pattern

The release script (`tools/release.sh`) auto-generates a migration-guide starter file at `docs/migrations/{from-major}-to-{to-major}.md` using output from `tools/validate_release.py`. The starter is partially populated (sections present, rows for each shape diff) so the release author only writes prose. Release is blocked unless the file exists *and* every required section is non-empty.

### Required sections

```markdown
# Migration: U0 v{from} → v{to}

## Breaking changes
<!-- one row per BR-rule diff, generated -->

## Required code changes per consumer
### U1
### U2
### U3

## Order of operations during rollout
<!-- BR-EVO-01 says all consumers redeploy as a unit; this section restates the procedure -->

## Rollback procedure
```

### What this prevents

- **Release without migration prose**: a one-developer project will skip writing a guide as soon as friction is non-trivial. Auto-population removes friction; mandatory sections prevent skipping the parts that actually matter.
- **Documentation lag**: the structural sections are derived from the same shape diff that gates the release, so the doc cannot describe a different change than the one being released.

### Stage gate

`tools/release.sh` invokes a section-completeness check; missing or empty section → release aborts.

---

## NFR / Pattern Coverage Map

Every NFR has at least one design pattern; every pattern is observable in `logical-components.md`.

| NFR | Pattern(s) | Test |
|---|---|---|
| PERF-01..02 | DP-U0-PERF-01 (fast path), DP-U0-CFG-01 (no per-class config drift) | PBT-13 (correctness, `fast`); perf microbenchmark (timing, `perf`) — separate tests |
| MEM-01 | DP-U0-REG-01 | mem test (`tracemalloc`) |
| MEM-02 | DP-U0-REG-01 (eager-at-import) | cold-load benchmark |
| MEM-03 | DP-U0-REG-01 (frozen snapshot) | complexity unit test (`fast`); per-call benchmark (`perf`, advisory) |
| EVO-01 | (operational; no design pattern) | docs only |
| EVO-02 | DP-U0-EVO-01 | release script section check |
| EVO-03 | (release-script shape diff; not in this doc) | release script |
| SEC-01 | DP-U0-SEC-02 | unit test on caps |
| SEC-02 | DP-U0-SEC-01 | `tools/check_regex.py` (`fast`), `redos-checker` (`perf`) |
| SEC-03 | DP-U0-REG-01 (sha256 on snapshot) | registry-loader unit test |
| SEC-04 | (gitleaks; not in this doc) | `perf` CI |
| REL-01..03 | DP-U0-ERR-01, DP-U0-ERR-02 | unit tests per typed exception |
| OBS-01 | DP-U0-ERR-01 + DP-U0-OBS-02 | unit test on each `_extra_log_fields` |
| OBS-02 | DP-U0-OBS-01 | unit test on `correlation_fields` |
| MAINT-01..03 | (project metadata; not in this doc) | lockfile + dep-allowlist tests |
| MAINT-04 | DP-U0-TEST-01 (strategies → shared) | CI split into `fast` / `perf` / `nightly` |
| MAINT-05..06 | DP-U0-EVO-01 | release script |

---

## Patterns Deliberately Not Used

To preempt scope creep:

- **Circuit breaker / retry / bulkhead** — runtime concerns owned by U1/U2/U3; U0 has no I/O and nothing to fail.
- **Dependency injection container** — all U0 helpers are pure functions or frozen dataclasses; nothing has lifecycle.
- **Plugin architecture for label registries** — registries are checked-in YAML; if a consumer needs to extend, they version-bump U0.
- **Adapter / facade for Pydantic** — Pydantic is a transitive dep of every consumer already; wrapping it would only add maintenance.
