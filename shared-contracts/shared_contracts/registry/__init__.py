"""LabelRegistry public surface (LC-U0-02).

Importing this package triggers the eager production load via
`loader._load_at_import()` (BR-REG-01). `load_from_directory` is exported for
tests and tooling — it does NOT mutate the module-level `REGISTRY`.
"""
from shared_contracts.registry.loader import (
    REGISTRY,
    LabelRegistry,
    RegistryLoadError,
    load_from_directory,
)
from shared_contracts.registry.snapshot import RegistrySnapshot

__all__ = [
    "REGISTRY",
    "LabelRegistry",
    "RegistryLoadError",
    "RegistrySnapshot",
    "load_from_directory",
]
