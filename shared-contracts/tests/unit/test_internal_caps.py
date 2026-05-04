"""Tests for the cap constants (Step 2). MAX_PAYLOAD_BYTES is a sentinel."""
from __future__ import annotations

from shared_contracts._internal import caps


def test_max_payload_bytes_sentinel() -> None:
    """Cross-mirror sentinel — U1's middleware reads this. If the value moves
    silently, U1 must rebuild against the new U0. A test pin here is the
    fastest way to surface that as a deliberate change in the diff."""
    assert caps.MAX_PAYLOAD_BYTES == 1_048_576


def test_other_caps_are_positive() -> None:
    # Sanity floor; not value-pinning. A negative or zero cap is always wrong.
    for name in [
        "IDENTIFIER_MAX",
        "TITLE_MAX",
        "DESCRIPTION_MAX",
        "INSTRUCTION_STEP_MAX",
        "INSTRUCTION_LIST_MAX",
        "INGREDIENT_LIST_MAX",
        "INGREDIENT_NAME_MAX",
        "INGREDIENT_RAW_MAX",
        "URL_MAX",
        "ERROR_MESSAGE_MAX",
        "LABEL_LIST_MAX",
        "SHOPPING_LIST_MAX",
        "SHOPPING_ITEM_NAME_MAX",
        "MEAL_PLAN_DAYS_MAX",
        "MEAL_SLOTS_PER_DAY_MAX",
        "DEPRECATION_REASON_MAX",
    ]:
        assert getattr(caps, name) > 0, f"{name} must be positive"


def test_caps_have_reasonable_upper_bounds() -> None:
    # Sanity ceiling; if any cap is multi-megabyte something has gone wrong.
    assert caps.MAX_PAYLOAD_BYTES <= 16 * 1024 * 1024
    assert caps.IDENTIFIER_MAX <= 256
    assert caps.MEAL_PLAN_DAYS_MAX <= 31
