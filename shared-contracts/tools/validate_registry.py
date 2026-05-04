#!/usr/bin/env python3
"""Validate the in-tree registry data: schema check + sha256 fixity.

Path-agnostic: loads via `registry.load_from_directory`. Defaults to the
package data directory; pass `--data DIR` to point elsewhere.
"""
from __future__ import annotations

import argparse
import pathlib
import sys

from shared_contracts.registry import RegistryLoadError, load_from_directory

DEFAULT_DATA_DIR = (
    pathlib.Path(__file__).resolve().parents[1]
    / "shared_contracts"
    / "registry"
    / "data"
)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--data",
        type=pathlib.Path,
        default=DEFAULT_DATA_DIR,
        help="registry YAML directory (default: package data)",
    )
    args = parser.parse_args(argv)

    try:
        registry = load_from_directory(args.data)
    except RegistryLoadError as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1

    snapshots = registry.snapshots
    if not snapshots:
        print(f"ERROR: no snapshots found under {args.data}", file=sys.stderr)
        return 1

    for (dim, ver), snap in sorted(snapshots.items()):
        active_n = len(snap.active)
        deprecated_n = len(snap.deprecated)
        print(
            f"OK {dim}@{ver}  active={active_n}  deprecated={deprecated_n}  "
            f"sha256={snap.sha256[:12]}..."
        )
    return 0


if __name__ == "__main__":
    sys.exit(main())
