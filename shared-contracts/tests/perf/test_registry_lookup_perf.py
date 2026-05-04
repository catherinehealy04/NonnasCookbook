"""Registry per-call lookup benchmark (NFR-U0-MEM-03 advisory only).

Soft target: ~1 µs per `is_known` call, well under 10 µs. NOT build-breaking
in `perf` CI; the build-breaking O(1) gate lives in
`tests/unit/test_registry_complexity.py`.
"""
from __future__ import annotations

import pytest

from shared_contracts.registry import REGISTRY

_SOFT_TARGET_S = 10e-6  # 10 µs


def test_is_known_advisory_lookup_perf(benchmark) -> None:
    benchmark(lambda: REGISTRY.is_known("cuisine", "italian", "1.0.0"))
    if benchmark.stats.stats.mean > _SOFT_TARGET_S:
        pytest.skip(
            f"is_known mean {benchmark.stats.stats.mean*1e6:.2f}µs above soft "
            f"target {_SOFT_TARGET_S*1e6:.0f}µs (advisory; investigate)"
        )
