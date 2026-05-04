"""Registry loader tests (SEC-03 sha256 fixity, BR-REG-01..04).

Every malformed/schema-violating-YAML test uses pytest's tmp_path so we never
mutate package data. The production import-time load is exercised by a
separate smoke test that just imports `shared_contracts.registry`.
"""
from __future__ import annotations

import hashlib
import pathlib

import pytest

from shared_contracts.registry import (
    REGISTRY,
    LabelRegistry,
    RegistryLoadError,
    load_from_directory,
)

_VALID_YAML = """\
dimension: meal_type
version: 1.0.0
entries:
  - value: breakfast
    introduced_in: "1.0.0"
    deprecated_in: null
    display_name: "Breakfast"
  - value: lunch
    introduced_in: "1.0.0"
    deprecated_in: null
    display_name: "Lunch"
"""

_DEPRECATED_YAML = """\
dimension: cuisine
version: 1.0.0
entries:
  - value: italian
    introduced_in: "1.0.0"
    deprecated_in: null
    display_name: "Italian"
  - value: paleo
    introduced_in: "1.0.0"
    deprecated_in: "1.0.0"
    deprecation_reason: "no longer used"
    replacement: "italian"
    display_name: "Paleo"
"""


def _write(tmp_path: pathlib.Path, name: str, content: str) -> None:
    (tmp_path / name).write_text(content)


def test_happy_path(tmp_path: pathlib.Path) -> None:
    _write(tmp_path, "meal_type.yaml", _VALID_YAML)
    reg = load_from_directory(tmp_path)

    assert reg.is_known("meal_type", "breakfast", "1.0.0") is True
    assert reg.is_known("meal_type", "lunch", "1.0.0") is True
    assert reg.is_known("meal_type", "dinner", "1.0.0") is False
    assert reg.active_version("meal_type") == "1.0.0"


def test_deprecated_entries(tmp_path: pathlib.Path) -> None:
    _write(tmp_path, "cuisine.yaml", _DEPRECATED_YAML)
    reg = load_from_directory(tmp_path)

    # Deprecated values still validate (BR-REG-03 split: producers must not
    # emit them, but old payloads must still parse).
    assert reg.is_known("cuisine", "paleo", "1.0.0") is True
    assert reg.is_deprecated("cuisine", "paleo", "1.0.0") is True
    assert reg.replacement_for("cuisine", "paleo", "1.0.0") == "italian"
    assert reg.is_deprecated("cuisine", "italian", "1.0.0") is False


def test_malformed_yaml_raises_clear_error(tmp_path: pathlib.Path) -> None:
    _write(tmp_path, "broken.yaml", "dimension: meal_type\n  version: [unclosed")
    with pytest.raises(RegistryLoadError, match="malformed YAML in broken.yaml"):
        load_from_directory(tmp_path)


def test_missing_required_field_raises(tmp_path: pathlib.Path) -> None:
    _write(tmp_path, "no_version.yaml", "dimension: meal_type\nentries: []\n")
    with pytest.raises(RegistryLoadError, match="missing required key 'version'"):
        load_from_directory(tmp_path)


def test_invalid_label_value_rejected(tmp_path: pathlib.Path) -> None:
    bad = """\
dimension: meal_type
version: 1.0.0
entries:
  - value: "Breakfast With Spaces"
    introduced_in: "1.0.0"
    deprecated_in: null
    display_name: "Breakfast"
"""
    _write(tmp_path, "bad_value.yaml", bad)
    with pytest.raises(RegistryLoadError, match="fails LABEL_VALUE"):
        load_from_directory(tmp_path)


def test_non_semver_version_rejected(tmp_path: pathlib.Path) -> None:
    bad = "dimension: meal_type\nversion: latest\nentries: []\n"
    _write(tmp_path, "bad_ver.yaml", bad)
    with pytest.raises(RegistryLoadError, match="must be SemVer"):
        load_from_directory(tmp_path)


def test_sha256_fixity(tmp_path: pathlib.Path) -> None:
    _write(tmp_path, "meal_type.yaml", _VALID_YAML)
    reg = load_from_directory(tmp_path)

    snap = reg.snapshots[("meal_type", "1.0.0")]
    raw_bytes = (tmp_path / "meal_type.yaml").read_bytes()
    expected = hashlib.sha256(raw_bytes).hexdigest()
    assert snap.sha256 == expected


def test_duplicate_dimension_version_rejected(tmp_path: pathlib.Path) -> None:
    _write(tmp_path, "a.yaml", _VALID_YAML)
    _write(tmp_path, "b.yaml", _VALID_YAML)  # same (dimension, version)
    with pytest.raises(RegistryLoadError, match="duplicate"):
        load_from_directory(tmp_path)


def test_production_import_smoke() -> None:
    """The eager-at-import path runs against package data without errors and
    yields a LabelRegistry exposing every seeded dimension."""
    assert isinstance(REGISTRY, LabelRegistry)
    assert REGISTRY.active_version("meal_type") == "1.0.0"
    assert REGISTRY.active_version("cuisine") == "1.0.0"
    assert REGISTRY.active_version("diet") == "1.0.0"
