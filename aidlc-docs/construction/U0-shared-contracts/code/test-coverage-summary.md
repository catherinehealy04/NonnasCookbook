# U0 Test Coverage Summary

Maps each NFR, BR, and PBT identifier to the file that enforces it.
CI job column: `fast` = required fast job; `perf` = required perf job; `nightly` = advisory.

## NFR Coverage

| NFR | Description | Test file(s) | CI job |
|---|---|---|---|
| NFR-U0-PERF-01 | Validation latency mean+2σ budget per model | `tests/perf/test_validation_latency.py` | perf |
| NFR-U0-PERF-02 | Linear or better scaling with payload size | `tests/perf/test_validation_linearity.py` | perf |
| NFR-U0-MEM-01..02 | Registry memory budgets (module-load + steady-state) | `tests/perf/test_registry_memory.py` | perf |
| NFR-U0-MEM-03 | Registry is_known is O(1) (build-breaking) | `tests/unit/test_registry_complexity.py` | fast |
| NFR-U0-MEM-03 | Advisory per-call microsecond benchmark | `tests/perf/test_registry_lookup_perf.py` | perf |
| NFR-U0-REL-01..03 | Typed exception hierarchy; correct codes | `tests/unit/test_typed_exceptions.py` | fast |
| NFR-U0-OBS-01 | _extra_log_fields() per exception | `tests/unit/test_typed_exceptions.py` | fast |
| NFR-U0-OBS-02 | correlation_fields(model) keys | `tests/unit/test_correlation_fields.py` | fast |
| NFR-U0-SEC-01 | MAX_PAYLOAD_BYTES sentinel cross-mirror | `tests/unit/test_internal_caps.py` | fast |
| NFR-U0-SEC-01 | Anchored regex safety (ReDoS defence) | `tools/check_regex.py` (pre-commit + fast CI) | fast |
| NFR-U0-MAINT-03 | Runtime deps subset of {pydantic, PyYAML} | `tests/unit/test_pyproject_runtime_deps.py` | fast |
| NFR-U0-MAINT-04 | Fast CI < 60s (unit + property) | `fast.yml` workflow budget | fast |

## BR Coverage

| Rule | Test file |
|---|---|
| BR-BASE-01 (extra=forbid inherited) | `tests/property/test_pbt_01_extra_forbid.py` |
| BR-BASE-03/06 (version compatibility) | `tests/unit/test_internal_version.py` |
| BR-VO-01 (Ingredient invariants) | `tests/property/test_pbt_08_ingredient.py` |
| BR-VO-02 (LabelEntry pattern/semver) | `tests/unit/test_registry_loader.py`, `tests/property/test_pbt_09_label_entry.py` |
| BR-VO-03..04 (ConfidenceReport bounds + keys) | `tests/property/test_pbt_03_confidence_bounds.py` |
| BR-CONF-02 (level_of thresholds) | `tests/property/test_pbt_07_level_of.py` |
| BR-ERR-01..02 (ErrorResponse shape + code map) | `tests/unit/test_error_response_schema.py` |
| BR-REG-01..04 (registry load/lookup) | `tests/unit/test_registry_loader.py` |
| BR-REG sha256 fixity | `tests/unit/test_registry_loader.py::test_sha256_fixity` |

## PBT Coverage

| PBT | Statement (abridged) | Test file | CI job |
|---|---|---|---|
| PBT-01 | CrossProcessModel subclasses declare extra=forbid | `tests/property/test_pbt_01_extra_forbid.py` | fast |
| PBT-02 | Round-trip via model_validate_json(model_dump_json()) | `tests/property/test_pbt_02_round_trip.py` | fast |
| PBT-03 | ConfidenceReport confidence values in [0.0, 1.0] | `tests/property/test_pbt_03_confidence_bounds.py` | fast |
| PBT-07 | level_of monotone, thresholds correct | `tests/property/test_pbt_07_level_of.py` | fast |
| PBT-08 | Ingredient name/raw non-empty, quantity ≥ 0 | `tests/property/test_pbt_08_ingredient.py` | fast |
| PBT-09 | Active registry labels validate; unknown rejected | `tests/property/test_pbt_09_label_entry.py` | fast |
| PBT-10 | Dump→load preserves every field | `tests/property/test_pbt_10_no_field_loss.py` | fast |
| PBT-11 | int/float/bool carry Strict; UUID/datetime/Enum do not | `tests/property/test_pbt_11_strict_marker.py` | fast |
| PBT-12 | MealPlanResult emits snake_case only | `tests/property/test_pbt_12_boundary_leak.py` | fast |
| PBT-13 | parse_json round-trip correctness (no timing) | `tests/property/test_pbt_13_fast_path.py` | fast |
| PBT-04..06 | (U1 — ErrorResponse/ErrorCode/PublicResponse) | _lives in U1 test suite_ | — |
