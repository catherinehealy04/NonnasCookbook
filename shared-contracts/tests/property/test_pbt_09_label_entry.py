"""PBT-09 — every LabelEntry drawn from REGISTRY validates; any value not in
the registry is rejected at validation time (registry-aware version)."""
from __future__ import annotations

import pytest
from hypothesis import given

from shared_contracts.errors.registry import UnknownLabelError
from shared_contracts.registry import REGISTRY
from shared_contracts.testing.strategies import label_entry_strategy
from shared_contracts.value_objects import LabelEntry


@given(label_entry_strategy())
def test_known_labels_validate(entry: LabelEntry) -> None:
    # Validates structurally; runtime registry check confirms membership.
    REGISTRY.require_known(entry.dimension, entry.value, entry.registry_version)


def test_unknown_label_is_rejected() -> None:
    with pytest.raises(UnknownLabelError):
        REGISTRY.require_known("cuisine", "definitely-not-a-cuisine", "1.0.0")
