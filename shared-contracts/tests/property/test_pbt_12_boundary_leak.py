"""PBT-12 — for every Hypothesis-generated MealPlanResult,
`model_dump_json()` emits snake_case throughout (no camelCase leakage from
PlanRequest or any nested type), and `model_validate_json` accepts only
snake_case input."""
from __future__ import annotations

import json
import re

from hypothesis import given

from shared_contracts.callbacks import MealPlanResult
from shared_contracts.testing.strategies import meal_plan_result_strategy

_CAMEL_RE = re.compile(r"[a-z][A-Z]")


def _walk_keys(obj):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield k
            yield from _walk_keys(v)
    elif isinstance(obj, list):
        for item in obj:
            yield from _walk_keys(item)


@given(meal_plan_result_strategy())
def test_meal_plan_result_emits_snake_case(m: MealPlanResult) -> None:
    payload = m.model_dump_json()
    decoded = json.loads(payload)
    for key in _walk_keys(decoded):
        assert not _CAMEL_RE.search(key), (
            f"camelCase leak: key {key!r} on the wire from MealPlanResult"
        )


@given(meal_plan_result_strategy())
def test_meal_plan_result_rejects_camel_case_input(m: MealPlanResult) -> None:
    """Sanity check: feeding a camelCase variant (if any field had aliasing)
    should not validate. We forge one by renaming `plan_id` to `planId` and
    confirm rejection — this catches a hypothetical regression where
    populate_by_name sneaks in for the cross-process boundary."""
    decoded = json.loads(m.model_dump_json())
    if "plan_id" not in decoded:
        return
    decoded["planId"] = decoded.pop("plan_id")
    raw = json.dumps(decoded).encode()
    try:
        MealPlanResult.model_validate_json(raw)
    except Exception:  # pydantic.ValidationError or wrapped
        return
    raise AssertionError("MealPlanResult unexpectedly accepted camelCase input")
