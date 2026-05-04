"""Registry complexity test (NFR-U0-MEM-03).

Asserts `is_known` cost is O(1) — i.e. the call cost when the registry has 100
entries is within a small constant factor of the cost when it has 10. Runs in
the `fast` CI job and is build-breaking. The advisory wall-clock benchmark
lives separately under `tests/perf/`.
"""
from __future__ import annotations

import pathlib
import time

from shared_contracts.registry import load_from_directory

_HEADER = "dimension: synth\nversion: 1.0.0\nentries:\n"
_ENTRY = '  - value: "v-{i}"\n    introduced_in: "1.0.0"\n    deprecated_in: null\n    display_name: "V {i}"\n'


def _write_synth(tmp_path: pathlib.Path, n_entries: int) -> None:
    body = _HEADER + "".join(_ENTRY.format(i=i) for i in range(n_entries))
    (tmp_path / "synth.yaml").write_text(body)


def _time_lookups(reg, value: str, version: str, iters: int) -> float:
    start = time.perf_counter()
    for _ in range(iters):
        reg.is_known("synth", value, version)
    return time.perf_counter() - start


def test_is_known_is_constant_time(tmp_path: pathlib.Path) -> None:
    small_dir = tmp_path / "small"
    big_dir = tmp_path / "big"
    small_dir.mkdir()
    big_dir.mkdir()

    _write_synth(small_dir, 10)
    _write_synth(big_dir, 100)

    small = load_from_directory(small_dir)
    big = load_from_directory(big_dir)

    iters = 50_000
    # Warm up to amortise import / first-touch overhead.
    _time_lookups(small, "v-0", "1.0.0", 1_000)
    _time_lookups(big, "v-0", "1.0.0", 1_000)

    t_small = _time_lookups(small, "v-0", "1.0.0", iters)
    t_big = _time_lookups(big, "v-0", "1.0.0", iters)

    # 5x is generous head-room for noisy CI without admitting linear cost
    # (which would be 10x). Adjust upward only with telemetry showing CI
    # variance, not test flakes.
    assert t_big < 5 * t_small, (
        f"is_known appears to scale with size: t_small={t_small:.4f}s, t_big={t_big:.4f}s"
    )
