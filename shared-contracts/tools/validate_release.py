#!/usr/bin/env python3
"""Shape-diff orchestration for releases (DP-U0-EVO-01).

First-release behaviour (no previous snapshot file):
  Writes a baseline snapshot to tools/_release_snapshots/{version}.json.
  No diff is attempted. Exits 0.

Subsequent-release behaviour:
  Loads the most recent snapshot, compares to current, emits a machine-
  readable shape diff. Exits 0 if compatible per BR-BASE-06 (no breaking
  changes without a major bump); exits 1 otherwise.
"""
from __future__ import annotations

import argparse
import json
import pathlib
import sys
import tomllib

ROOT = pathlib.Path(__file__).resolve().parents[1]
SNAPSHOT_DIR = ROOT / "tools" / "_release_snapshots"


def _current_version() -> str:
    return tomllib.loads((ROOT / "pyproject.toml").read_text())["project"]["version"]


def _most_recent_snapshot() -> tuple[str, dict] | None:
    """Return (version, snapshot_dict) for the most recent file, or None."""
    files = sorted(SNAPSHOT_DIR.glob("*.json"))
    if not files:
        return None
    path = files[-1]
    return path.stem, json.loads(path.read_text())


def _build_current() -> dict:
    from tools.snapshot_schema import build_snapshot
    return build_snapshot()


def _model_diff(prev: dict, curr: dict) -> list[dict]:
    """Return list of {kind, model, detail} describing breaking changes."""
    issues: list[dict] = []
    prev_models = prev.get("models", {})
    curr_models = curr.get("models", {})

    for model, schema in prev_models.items():
        if model not in curr_models:
            issues.append({"kind": "model_removed", "model": model, "detail": ""})
    for model, schema in curr_models.items():
        if model not in prev_models:
            continue  # new models are backward-compatible
        if json.dumps(schema, sort_keys=True) != json.dumps(prev_models[model], sort_keys=True):
            issues.append(
                {
                    "kind": "schema_changed",
                    "model": model,
                    "detail": "schema JSON differs — review for field additions/removals/renames",
                }
            )
    return issues


def _registry_diff(prev: dict, curr: dict) -> list[dict]:
    prev_reg = prev.get("registry", {})
    curr_reg = curr.get("registry", {})
    issues: list[dict] = []
    for key, sha in prev_reg.items():
        if key not in curr_reg:
            issues.append({"kind": "registry_removed", "key": key, "detail": ""})
        elif curr_reg[key] != sha:
            issues.append(
                {"kind": "registry_changed", "key": key, "detail": "sha256 changed"}
            )
    return issues


def _is_major_bump(prev_ver: str, curr_ver: str) -> bool:
    return curr_ver.split(".")[0] != prev_ver.split(".")[0]


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--baseline",
        action="store_true",
        help="Force first-release mode (write baseline, skip diff)",
    )
    args = parser.parse_args(argv)

    curr_ver = _current_version()
    curr_snapshot = _build_current()

    SNAPSHOT_DIR.mkdir(parents=True, exist_ok=True)
    out_path = SNAPSHOT_DIR / f"{curr_ver}.json"

    if args.baseline:
        out_path.write_text(json.dumps(curr_snapshot, indent=2, sort_keys=True))
        print(f"baseline written: {out_path}")
        return 0

    prev = _most_recent_snapshot()
    if prev is None:
        out_path.write_text(json.dumps(curr_snapshot, indent=2, sort_keys=True))
        print(f"first release — baseline written: {out_path}")
        return 0

    prev_ver, prev_snapshot = prev
    print(f"comparing {prev_ver} → {curr_ver}")

    model_issues = _model_diff(prev_snapshot, curr_snapshot)
    reg_issues = _registry_diff(prev_snapshot, curr_snapshot)
    all_issues = model_issues + reg_issues

    diff = {
        "from_version": prev_ver,
        "to_version": curr_ver,
        "breaking": all_issues,
        "compatible": not all_issues,
    }
    print(json.dumps(diff, indent=2))

    if all_issues and not _is_major_bump(prev_ver, curr_ver):
        print("ERROR: breaking changes without a major version bump", file=sys.stderr)
        return 1

    out_path.write_text(json.dumps(curr_snapshot, indent=2, sort_keys=True))
    print(f"snapshot written: {out_path}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
