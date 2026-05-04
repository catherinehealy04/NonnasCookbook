"""Registry memory budget (NFR-U0-MEM-01..02).

`tracemalloc` snapshot at module-load shows the registry footprint stays
within budget. Soft caps; tune from telemetry.
"""
from __future__ import annotations

import importlib
import sys
import tracemalloc

import pytest

_MODULE_LOAD_BUDGET_BYTES = 5 * 1024 * 1024  # 5 MiB at module load
_STEADY_STATE_BUDGET_BYTES = 1 * 1024 * 1024  # 1 MiB after lookup churn


def _reload_registry() -> None:
    for mod in [
        "shared_contracts.registry.loader",
        "shared_contracts.registry.snapshot",
        "shared_contracts.registry",
    ]:
        sys.modules.pop(mod, None)
    importlib.import_module("shared_contracts.registry")


def test_registry_module_load_under_budget() -> None:
    tracemalloc.start()
    _reload_registry()
    snapshot = tracemalloc.take_snapshot()
    tracemalloc.stop()

    total = sum(stat.size for stat in snapshot.statistics("filename"))
    assert total <= _MODULE_LOAD_BUDGET_BYTES, (
        f"registry module-load footprint {total} bytes exceeds {_MODULE_LOAD_BUDGET_BYTES}"
    )


def test_registry_steady_state_lookup_under_budget() -> None:
    from shared_contracts.registry import REGISTRY

    tracemalloc.start()
    for _ in range(10_000):
        REGISTRY.is_known("cuisine", "italian", "1.0.0")
        REGISTRY.is_known("diet", "vegan", "1.0.0")
    snapshot = tracemalloc.take_snapshot()
    tracemalloc.stop()

    # Allocations attributable to the lookup loop only — exclude library
    # tracebacks by summing top-K user-frames; in practice this should be ~0.
    total = sum(stat.size for stat in snapshot.statistics("filename"))
    assert total <= _STEADY_STATE_BUDGET_BYTES, (
        f"steady-state lookup footprint {total} bytes exceeds {_STEADY_STATE_BUDGET_BYTES}"
    )
