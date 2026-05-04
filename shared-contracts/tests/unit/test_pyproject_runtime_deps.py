"""Runtime dependency allowlist (NFR-U0-MAINT-03).

`shared_contracts` runtime dependencies must be a subset of {pydantic, PyYAML}.
Anything beyond that — observability libs, HTTP clients, ORMs — is out of
scope for U0 and must live downstream.
"""
from __future__ import annotations

import pathlib
import sys
import tomllib

_ALLOWED = {"pydantic", "pyyaml"}


def _project_root() -> pathlib.Path:
    return pathlib.Path(__file__).resolve().parents[2]


def _dep_name(spec: str) -> str:
    """Strip version constraints / extras to get the bare distribution name."""
    for sep in (">=", "<=", "==", "~=", "!=", ">", "<", "[", " ", ";"):
        idx = spec.find(sep)
        if idx != -1:
            spec = spec[:idx]
    return spec.strip().lower()


def test_runtime_dependencies_within_allowlist() -> None:
    pyproject = _project_root() / "pyproject.toml"
    data = tomllib.loads(pyproject.read_text())
    deps = data["project"]["dependencies"]
    actual = {_dep_name(d) for d in deps}
    extras = actual - _ALLOWED
    assert not extras, (
        f"runtime dependencies outside allowlist {_ALLOWED}: {sorted(extras)}"
    )


def test_python_pin_is_3_12() -> None:
    pyproject = _project_root() / "pyproject.toml"
    data = tomllib.loads(pyproject.read_text())
    assert data["project"]["requires-python"] == "==3.12.*"
    # Also confirm we're actually running on 3.12 in CI.
    assert sys.version_info[:2] == (3, 12)
