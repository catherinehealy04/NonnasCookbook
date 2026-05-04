#!/usr/bin/env python3
"""Emit a deterministic JSON snapshot of every cross-process model's
`model_json_schema()` plus every RegistrySnapshot sha256.

Output: tools/_release_snapshots/{version}.json
Used by `validate_release.py` and `release.sh`.
"""
from __future__ import annotations

import argparse
import importlib
import json
import pathlib
import sys
import tomllib

import shared_contracts  # noqa: F401  ensure subclasses are registered

from shared_contracts._internal.base_models import CrossProcessModel, PublicAPIModel
from shared_contracts.registry import REGISTRY

ROOT = pathlib.Path(__file__).resolve().parents[1]
SNAPSHOT_DIR = ROOT / "tools" / "_release_snapshots"


def _all_concrete_subclasses(cls: type) -> list[type]:
    out: list[type] = []
    for sub in cls.__subclasses__():
        out.append(sub)
        out.extend(_all_concrete_subclasses(sub))
    return out


def _read_version() -> str:
    pyproject = ROOT / "pyproject.toml"
    return tomllib.loads(pyproject.read_text())["project"]["version"]


def build_snapshot() -> dict:
    schemas: dict[str, dict] = {}
    for cls in sorted(
        _all_concrete_subclasses(CrossProcessModel) + _all_concrete_subclasses(PublicAPIModel),
        key=lambda c: c.__name__,
    ):
        schemas[cls.__name__] = cls.model_json_schema()

    registry = {
        f"{dim}@{ver}": snap.sha256
        for (dim, ver), snap in sorted(REGISTRY.snapshots.items())
    }
    return {"models": schemas, "registry": registry}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=pathlib.Path, default=None)
    args = parser.parse_args(argv)

    SNAPSHOT_DIR.mkdir(parents=True, exist_ok=True)
    out = args.out or (SNAPSHOT_DIR / f"{_read_version()}.json")

    snapshot = build_snapshot()
    out.write_text(json.dumps(snapshot, indent=2, sort_keys=True))
    print(f"wrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
