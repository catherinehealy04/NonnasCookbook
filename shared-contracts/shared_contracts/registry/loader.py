"""LabelRegistry loader (LC-U0-02, DP-U0-REG-01, BR-REG-01..04).

Two entry points:
  * `_load_at_import()` (private) — production path. Hard-coded to
    `shared_contracts/registry/data/`. Called once at module import. Failure
    crashes consumer-process startup intentionally (BR-REG-01, "loud and
    early").
  * `load_from_directory(path)` — public-but-not-re-exported. Loads from an
    arbitrary directory and returns a fresh `LabelRegistry`. The seam tests
    use to exercise malformed/schema-violating YAML against `tmp_path` rather
    than mutating package data.

Both share `_parse_directory()`. No env-var hooks.
"""
from __future__ import annotations

import hashlib
import pathlib
from dataclasses import dataclass
from types import MappingProxyType
from typing import Any, Mapping

import yaml

from shared_contracts._internal.patterns import LABEL_VALUE, SEMVER
from shared_contracts.errors.registry import (
    UnknownLabelError,
    UnknownRegistryVersionError,
)
from shared_contracts.registry.snapshot import RegistrySnapshot

_PACKAGE_DATA_DIR = pathlib.Path(__file__).parent / "data"


class RegistryLoadError(Exception):
    """Raised when a YAML file cannot be parsed or fails the schema check.

    Wraps yaml.YAMLError / KeyError / ValueError with the offending file path
    so the production import-failure log line is actionable rather than a bare
    PyYAML traceback (BR-REG-01).
    """


@dataclass(frozen=True, slots=True)
class LabelRegistry:
    """Read-only API around a (dimension, version) → RegistrySnapshot map.

    Look-ups are O(1): the map is keyed and snapshots use frozenset / dict.
    """

    snapshots: Mapping[tuple[str, str], RegistrySnapshot]
    active_versions: Mapping[str, str]

    def is_known(self, dimension: str, value: str, version: str) -> bool:
        snap = self.snapshots.get((dimension, version))
        if snap is None:
            return False
        return snap.is_known(value)

    def is_deprecated(self, dimension: str, value: str, version: str) -> bool:
        snap = self.snapshots.get((dimension, version))
        if snap is None:
            return False
        return snap.is_deprecated(value)

    def replacement_for(
        self, dimension: str, value: str, version: str
    ) -> str | None:
        snap = self.snapshots.get((dimension, version))
        if snap is None:
            return None
        return snap.replacement_for.get(value)

    def active_version(self, dimension: str) -> str:
        try:
            return self.active_versions[dimension]
        except KeyError:
            raise UnknownRegistryVersionError(
                f"no active version for dimension {dimension!r}",
                dimension=dimension,
                version="",
            ) from None

    def require_known(
        self, dimension: str, value: str, version: str
    ) -> None:
        """Raise UnknownLabelError if the (dimension, value) pair is not known
        in the active snapshot for that version. Used by LabelEntry validators
        in consumer code (BR-REG-04)."""
        if (dimension, version) not in self.snapshots:
            raise UnknownRegistryVersionError(
                f"unknown registry version: {dimension}/{version}",
                dimension=dimension,
                version=version,
            )
        if not self.is_known(dimension, value, version):
            raise UnknownLabelError(
                f"unknown label: {dimension}/{value}@{version}",
                dimension=dimension,
                value=value,
                version=version,
            )


def _parse_one_file(path: pathlib.Path) -> RegistrySnapshot:
    raw_bytes = path.read_bytes()
    sha256 = hashlib.sha256(raw_bytes).hexdigest()
    try:
        doc = yaml.safe_load(raw_bytes)
    except yaml.YAMLError as exc:
        raise RegistryLoadError(
            f"malformed YAML in {path.name}: {exc}"
        ) from exc

    if not isinstance(doc, dict):
        raise RegistryLoadError(
            f"{path.name}: top-level must be a mapping, got {type(doc).__name__}"
        )

    try:
        dimension = doc["dimension"]
        version = doc["version"]
        entries = doc["entries"]
    except KeyError as exc:
        raise RegistryLoadError(
            f"{path.name}: missing required key {exc.args[0]!r}"
        ) from exc

    if not isinstance(dimension, str) or not dimension:
        raise RegistryLoadError(f"{path.name}: 'dimension' must be a non-empty string")
    if not isinstance(version, str) or not SEMVER.matches(version):
        raise RegistryLoadError(f"{path.name}: 'version' must be SemVer")
    if not isinstance(entries, list):
        raise RegistryLoadError(f"{path.name}: 'entries' must be a list")

    active: set[str] = set()
    deprecated: set[str] = set()
    deprecation_reasons: dict[str, str] = {}
    replacement_for: dict[str, str] = {}
    display_names: dict[str, str] = {}

    for idx, entry in enumerate(entries):
        if not isinstance(entry, dict):
            raise RegistryLoadError(
                f"{path.name}: entries[{idx}] must be a mapping"
            )
        try:
            value = entry["value"]
            introduced_in = entry["introduced_in"]
            display_name = entry["display_name"]
        except KeyError as exc:
            raise RegistryLoadError(
                f"{path.name}: entries[{idx}] missing key {exc.args[0]!r}"
            ) from exc

        deprecated_in = entry.get("deprecated_in")
        replacement = entry.get("replacement")
        deprecation_reason = entry.get("deprecation_reason")

        if not LABEL_VALUE.matches(value):
            raise RegistryLoadError(
                f"{path.name}: entries[{idx}].value {value!r} fails LABEL_VALUE"
            )
        if not SEMVER.matches(introduced_in):
            raise RegistryLoadError(
                f"{path.name}: entries[{idx}].introduced_in must be SemVer"
            )
        if deprecated_in is not None and not SEMVER.matches(deprecated_in):
            raise RegistryLoadError(
                f"{path.name}: entries[{idx}].deprecated_in must be null or SemVer"
            )

        display_names[value] = display_name
        if deprecated_in is None:
            active.add(value)
        else:
            deprecated.add(value)
            if deprecation_reason:
                deprecation_reasons[value] = deprecation_reason
            if replacement:
                replacement_for[value] = replacement

    return RegistrySnapshot(
        dimension=dimension,
        version=version,
        active=frozenset(active),
        deprecated=frozenset(deprecated),
        deprecation_reasons=MappingProxyType(deprecation_reasons),
        replacement_for=MappingProxyType(replacement_for),
        display_names=MappingProxyType(display_names),
        sha256=sha256,
    )


def _parse_directory(
    path: pathlib.Path,
) -> tuple[Mapping[tuple[str, str], RegistrySnapshot], Mapping[str, str]]:
    if not path.is_dir():
        raise RegistryLoadError(f"registry directory not found: {path}")

    snapshots: dict[tuple[str, str], RegistrySnapshot] = {}
    active_versions: dict[str, str] = {}
    for yaml_path in sorted(path.glob("*.yaml")):
        snap = _parse_one_file(yaml_path)
        key = (snap.dimension, snap.version)
        if key in snapshots:
            raise RegistryLoadError(
                f"duplicate (dimension, version): {snap.dimension}/{snap.version}"
            )
        snapshots[key] = snap
        # Latest-loaded version per dimension wins (sorted by filename — single
        # active version per dimension in this iteration; multi-version
        # support arrives with the first major bump that needs it).
        active_versions[snap.dimension] = snap.version

    return MappingProxyType(snapshots), MappingProxyType(active_versions)


def load_from_directory(path: pathlib.Path) -> LabelRegistry:
    """Public-but-not-re-exported. Tests + tooling load from arbitrary paths
    via this function; production goes through `_load_at_import` only."""
    snapshots, active_versions = _parse_directory(path)
    return LabelRegistry(snapshots=snapshots, active_versions=active_versions)


def _load_at_import() -> LabelRegistry:
    """Production path — reads `shared_contracts/registry/data/`.

    Failure here is intentional and crashes process startup (BR-REG-01,
    DP-U0-REG-01). The wrapped RegistryLoadError carries the offending file
    name in its message.
    """
    return load_from_directory(_PACKAGE_DATA_DIR)


REGISTRY: LabelRegistry = _load_at_import()
