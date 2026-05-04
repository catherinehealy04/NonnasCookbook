"""RegistrySnapshot — frozen per-(dimension, version) record (LC-U0-02).

Constructed by the loader from a YAML source file. `sha256` is computed over
the raw bytes of the source file so consumers can detect tampering between
build and load (DP-U0-SEC-03).
"""
from __future__ import annotations

from dataclasses import dataclass, field
from types import MappingProxyType
from typing import Mapping


@dataclass(frozen=True, slots=True)
class RegistrySnapshot:
    dimension: str
    version: str
    active: frozenset[str]
    deprecated: frozenset[str]
    deprecation_reasons: Mapping[str, str] = field(default_factory=lambda: MappingProxyType({}))
    replacement_for: Mapping[str, str] = field(default_factory=lambda: MappingProxyType({}))
    display_names: Mapping[str, str] = field(default_factory=lambda: MappingProxyType({}))
    sha256: str = ""

    def is_known(self, value: str) -> bool:
        """O(1) — value is currently valid (active OR deprecated; both validate)."""
        return value in self.active or value in self.deprecated

    def is_deprecated(self, value: str) -> bool:
        """O(1)."""
        return value in self.deprecated
