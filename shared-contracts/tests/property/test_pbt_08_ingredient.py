"""PBT-08 — every Hypothesis-generated Ingredient satisfies the BR-VO-01
invariants: name/raw non-empty after strip, quantity >= 0 if present."""
from __future__ import annotations

from hypothesis import given

from shared_contracts.testing.strategies import ingredient_strategy
from shared_contracts.value_objects import Ingredient


@given(ingredient_strategy)
def test_ingredient_invariants(ing: Ingredient) -> None:
    assert ing.name.strip() != ""
    assert ing.raw.strip() != ""
    if ing.quantity is not None:
        assert ing.quantity >= 0
