from backend_api.exceptions import InvalidTransitionError

# Immutable transition table (DP-U1-STATUS-01).
# ("PENDING", "FAILED") is a system-initiated transition for upload enqueue failure (BR-STATUS-08).
RECIPE_ALLOWED_TRANSITIONS: frozenset[tuple[str, str]] = frozenset({
    ("PENDING",         "IN_PROGRESS"),      # worker calls /internal/{id}/start
    ("IN_PROGRESS",     "AWAITING_REVIEW"),  # extraction-result callback
    ("IN_PROGRESS",     "FAILED"),           # worker JobFailure callback
    ("AWAITING_REVIEW", "APPROVED"),         # admin approve
    ("AWAITING_REVIEW", "REJECTED"),         # admin reject
    ("REJECTED",        "PENDING"),          # admin reprocess
    ("FAILED",          "PENDING"),          # admin reprocess
    ("PENDING",         "FAILED"),           # system — upload enqueue failure only (BR-STATUS-08)
})

MEAL_PLAN_ALLOWED_TRANSITIONS: frozenset[tuple[str, str]] = frozenset({
    ("PENDING",     "IN_PROGRESS"),  # worker calls /internal/meal-plans/{id}/start
    ("IN_PROGRESS", "APPROVED"),     # MealPlanResult callback
    ("IN_PROGRESS", "FAILED"),       # JobFailure callback
})


def transition_recipe(from_status: str, to_status: str) -> None:
    """Raise InvalidTransitionError if the transition is not allowed."""
    if (from_status, to_status) not in RECIPE_ALLOWED_TRANSITIONS:
        raise InvalidTransitionError(
            f"Invalid recipe transition: {from_status!r} → {to_status!r}"
        )


def transition_meal_plan(from_status: str, to_status: str) -> None:
    """Raise InvalidTransitionError if the transition is not allowed."""
    if (from_status, to_status) not in MEAL_PLAN_ALLOWED_TRANSITIONS:
        raise InvalidTransitionError(
            f"Invalid meal plan transition: {from_status!r} → {to_status!r}"
        )
