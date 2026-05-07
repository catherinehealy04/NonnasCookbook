"""PBT-U1-01: StatusMachine transition table tests."""
import pytest
from hypothesis import given, settings
from hypothesis import strategies as st

from backend_api.domain.status_machine import (
    MEAL_PLAN_ALLOWED_TRANSITIONS,
    RECIPE_ALLOWED_TRANSITIONS,
    transition_meal_plan,
    transition_recipe,
)
from backend_api.exceptions import InvalidTransitionError

RECIPE_STATUSES = ["PENDING", "IN_PROGRESS", "AWAITING_REVIEW", "APPROVED", "REJECTED", "FAILED"]
MEAL_PLAN_STATUSES = ["PENDING", "IN_PROGRESS", "APPROVED", "FAILED"]


def test_recipe_allowed_transitions_succeed():
    for from_s, to_s in RECIPE_ALLOWED_TRANSITIONS:
        transition_recipe(from_s, to_s)  # should not raise


def test_recipe_invalid_transitions_raise():
    for from_s in RECIPE_STATUSES:
        for to_s in RECIPE_STATUSES:
            if (from_s, to_s) not in RECIPE_ALLOWED_TRANSITIONS:
                with pytest.raises(InvalidTransitionError):
                    transition_recipe(from_s, to_s)


def test_recipe_includes_br_status_08():
    """BR-STATUS-08: PENDING → FAILED must be a valid transition (upload enqueue failure)."""
    assert ("PENDING", "FAILED") in RECIPE_ALLOWED_TRANSITIONS


def test_meal_plan_allowed_transitions_succeed():
    for from_s, to_s in MEAL_PLAN_ALLOWED_TRANSITIONS:
        transition_meal_plan(from_s, to_s)


def test_meal_plan_invalid_transitions_raise():
    for from_s in MEAL_PLAN_STATUSES:
        for to_s in MEAL_PLAN_STATUSES:
            if (from_s, to_s) not in MEAL_PLAN_ALLOWED_TRANSITIONS:
                with pytest.raises(InvalidTransitionError):
                    transition_meal_plan(from_s, to_s)


@given(
    from_s=st.sampled_from(RECIPE_STATUSES),
    to_s=st.sampled_from(RECIPE_STATUSES),
)
@settings(max_examples=50)
def test_recipe_transition_never_silent_failure(from_s, to_s):
    """Every (from, to) pair either succeeds or raises InvalidTransitionError — never crashes."""
    try:
        transition_recipe(from_s, to_s)
    except InvalidTransitionError:
        pass
