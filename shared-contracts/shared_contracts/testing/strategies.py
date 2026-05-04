"""Hypothesis strategies for U0 contracts (DP-U0-TEST-01, LC-U0-09).

Published under `shared_contracts[testing]` so U1/U2/U3 import these directly
rather than rolling their own (cross-unit obligation X-NFRD-04). Strategies
are deterministic given a Hypothesis seed and respect every BR (e.g.,
`label_entry_strategy` only emits values present in `REGISTRY`).
"""
from __future__ import annotations

from datetime import datetime, timezone
from typing import cast
from uuid import UUID

from hypothesis import strategies as st

from shared_contracts.callbacks import (
    ExtractionResult,
    MealPlanResult,
    PartialExtractedRecipe,
)
from shared_contracts.jobs import ExtractionJob, MealPlanJob
from shared_contracts.public import MealPlan, ProcessingStatus, RecipeDetail, ReviewStatus
from shared_contracts.registry import REGISTRY
from shared_contracts.value_objects import (
    ConfidenceLevel,
    ConfidenceReport,
    ExtractionMethod,
    Ingredient,
    LabelEntry,
    MealPlanDay,
    MealPlanPayload,
    MealPlanType,
    MealSlot,
    PlanRequest,
    RECIPE_FIELD_NAMES,
    ShoppingList,
    ShoppingListItem,
)

# ---------------------------------------------------------------------------
# Primitives
# ---------------------------------------------------------------------------

correlation_id_strategy = st.uuids()


def _kebab(min_len: int = 1, max_len: int = 32) -> st.SearchStrategy[str]:
    head = st.text(alphabet="abcdefghijklmnopqrstuvwxyz", min_size=1, max_size=1)
    tail = st.text(alphabet="abcdefghijklmnopqrstuvwxyz0123456789-", min_size=0, max_size=max_len - 1)
    return st.builds(lambda h, t: (h + t).rstrip("-"), head, tail).filter(
        lambda s: min_len <= len(s) <= max_len and not s.endswith("-") and "--" not in s
    )


kebab_case_strategy = _kebab()

semver_strategy = st.builds(
    lambda a, b, c: f"{a}.{b}.{c}",
    st.integers(min_value=0, max_value=99),
    st.integers(min_value=0, max_value=99),
    st.integers(min_value=0, max_value=99),
)

iso_datetime_strategy = st.datetimes(
    min_value=datetime(2020, 1, 1),
    max_value=datetime(2035, 12, 31),
).map(lambda d: d.replace(tzinfo=timezone.utc))


# ---------------------------------------------------------------------------
# Value objects
# ---------------------------------------------------------------------------


def label_entry_strategy(
    dimension: str | None = None, version: str | None = None
) -> st.SearchStrategy[LabelEntry]:
    """Draw LabelEntry instances from the active production registry.

    Defaults: pick a random known (dimension, version) pair from REGISTRY.
    """
    pairs = list(REGISTRY.snapshots.keys())
    if dimension is not None and version is not None:
        pairs = [(d, v) for d, v in pairs if d == dimension and v == version]
    elif dimension is not None:
        pairs = [(d, v) for d, v in pairs if d == dimension]

    if not pairs:
        raise ValueError(
            f"no registry entries for dimension={dimension!r} version={version!r}"
        )

    @st.composite
    def _gen(draw: st.DrawFn) -> LabelEntry:
        dim, ver = draw(st.sampled_from(pairs))
        snap = REGISTRY.snapshots[(dim, ver)]
        # Active values only (BR-REG-03 — producers must not emit deprecated).
        actives = sorted(snap.active)
        value = draw(st.sampled_from(actives))
        return LabelEntry(dimension=dim, value=value, registry_version=ver)

    return _gen()


version_envelope_strategy = semver_strategy

ingredient_strategy = st.builds(
    lambda name, qty, unit, raw: Ingredient(name=name, quantity=qty, unit=unit, raw=raw),
    st.text(min_size=1, max_size=80).filter(lambda s: s.strip() != ""),
    st.one_of(st.none(), st.floats(min_value=0.0, max_value=10_000.0, allow_nan=False, allow_infinity=False)),
    st.one_of(st.none(), st.sampled_from(["g", "kg", "ml", "l", "tsp", "tbsp", "cup"])),
    st.text(min_size=1, max_size=200).filter(lambda s: s.strip() != ""),
)


@st.composite
def confidence_report_strategy(draw: st.DrawFn) -> ConfidenceReport:
    keys = sorted(RECIPE_FIELD_NAMES)
    chosen = draw(st.lists(st.sampled_from(keys), min_size=1, unique=True))
    floats = st.floats(min_value=0.0, max_value=1.0, allow_nan=False, allow_infinity=False)
    field_confidence = {k: draw(floats) for k in chosen}
    extraction_method = {k: draw(st.sampled_from(list(ExtractionMethod))) for k in chosen}
    overall = draw(floats)
    return ConfidenceReport(
        overall_confidence=overall,
        field_confidence=field_confidence,
        extraction_method=extraction_method,
        calibrator_version="calibrator-1.0",
    )


# ---------------------------------------------------------------------------
# Cross-process payloads
# ---------------------------------------------------------------------------

extraction_job_strategy = st.builds(
    ExtractionJob,
    schema_version=st.just("1.0.0"),
    job_id=st.uuids(),
    idempotency_key=st.uuids(),
    recipe_id=st.uuids(),
    scan_paths=st.lists(st.text(min_size=1, max_size=200), min_size=1, max_size=5),
    requested_by_user_id=st.uuids(),
    requested_at=iso_datetime_strategy,
    attempt=st.integers(min_value=1, max_value=5),
    correlation_id=st.uuids(),
)


@st.composite
def plan_request_strategy(draw: st.DrawFn) -> PlanRequest:
    return PlanRequest(
        plan_type=draw(st.sampled_from(list(MealPlanType))),
        target_days=draw(st.integers(min_value=1, max_value=14)),
        servings_per_meal=draw(st.integers(min_value=1, max_value=12)),
        dietary_filters=draw(st.lists(label_entry_strategy("diet", "1.0.0"), max_size=3)),
        cuisine_preferences=draw(st.lists(label_entry_strategy("cuisine", "1.0.0"), max_size=3)),
        exclude_recipe_ids=draw(st.lists(st.uuids(), max_size=5)),
        notes=draw(st.one_of(st.none(), st.text(max_size=200))),
    )


@st.composite
def meal_plan_job_strategy(draw: st.DrawFn) -> MealPlanJob:
    return MealPlanJob(
        schema_version="1.0.0",
        job_id=draw(st.uuids()),
        idempotency_key=draw(st.uuids()),
        plan_id=draw(st.uuids()),
        request=draw(plan_request_strategy()),
        requested_by_user_id=draw(st.uuids()),
        requested_at=draw(iso_datetime_strategy),
        attempt=draw(st.integers(min_value=1, max_value=5)),
        correlation_id=draw(st.uuids()),
    )


@st.composite
def partial_extracted_recipe_strategy(draw: st.DrawFn) -> PartialExtractedRecipe:
    return PartialExtractedRecipe(
        title=draw(st.one_of(st.none(), st.text(min_size=1, max_size=80))),
        description=draw(st.one_of(st.none(), st.text(max_size=400))),
        ingredients=draw(
            st.one_of(st.none(), st.lists(ingredient_strategy, min_size=1, max_size=5))
        ),
        instructions=draw(
            st.one_of(st.none(), st.lists(st.text(min_size=1, max_size=200), max_size=5))
        ),
        cuisine=draw(
            st.one_of(st.none(), st.lists(label_entry_strategy("cuisine", "1.0.0"), max_size=2))
        ),
        course=draw(st.one_of(st.none(), st.just([]))),
        dietary=draw(
            st.one_of(st.none(), st.lists(label_entry_strategy("diet", "1.0.0"), max_size=2))
        ),
        season=draw(st.one_of(st.none(), st.just([]))),
        servings=draw(st.one_of(st.none(), st.integers(min_value=1, max_value=12))),
        cook_time_minutes=draw(st.one_of(st.none(), st.integers(min_value=0, max_value=600))),
        prep_time_minutes=draw(st.one_of(st.none(), st.integers(min_value=0, max_value=600))),
    )


@st.composite
def extraction_result_strategy(draw: st.DrawFn) -> ExtractionResult:
    return ExtractionResult(
        schema_version="1.0.0",
        job_id=draw(st.uuids()),
        idempotency_key=draw(st.uuids()),
        recipe_id=draw(st.uuids()),
        extracted=draw(partial_extracted_recipe_strategy()),
        confidence=draw(confidence_report_strategy()),
        classifier_version="classifier-1.0",
        extraction_llm_version="llm-1.0",
        completed_at=draw(iso_datetime_strategy),
        duration_ms=draw(st.integers(min_value=0, max_value=600_000)),
        correlation_id=draw(st.uuids()),
    )


@st.composite
def meal_slot_strategy(draw: st.DrawFn) -> MealSlot:
    return MealSlot(
        slot=draw(st.sampled_from(["breakfast", "lunch", "dinner", "snack"])),
        recipe_id=draw(st.uuids()),
        servings=draw(st.integers(min_value=1, max_value=12)),
        notes=draw(st.one_of(st.none(), st.text(max_size=80))),
    )


@st.composite
def meal_plan_day_strategy(draw: st.DrawFn) -> MealPlanDay:
    return MealPlanDay(
        day_index=draw(st.integers(min_value=0, max_value=13)),
        meals=draw(st.lists(meal_slot_strategy(), max_size=4)),
    )


@st.composite
def shopping_list_strategy(draw: st.DrawFn) -> ShoppingList:
    items = draw(
        st.lists(
            st.builds(
                ShoppingListItem,
                name=st.text(min_size=1, max_size=80).filter(lambda s: s.strip() != ""),
                quantity=st.one_of(st.none(), st.floats(min_value=0.0, max_value=1000.0, allow_nan=False, allow_infinity=False)),
                unit=st.one_of(st.none(), st.sampled_from(["g", "kg", "ml", "tsp"])),
                source_recipe_ids=st.lists(st.uuids(), max_size=5),
                raw_lines=st.lists(st.text(max_size=80), max_size=5),
            ),
            max_size=10,
        )
    )
    return ShoppingList(items=items, generated_at=draw(iso_datetime_strategy))


@st.composite
def meal_plan_payload_strategy(draw: st.DrawFn) -> MealPlanPayload:
    return MealPlanPayload(
        plan_id=draw(st.uuids()),
        request=draw(plan_request_strategy()),
        days=draw(st.lists(meal_plan_day_strategy(), max_size=7)),
        shopping_list=draw(shopping_list_strategy()),
        generated_at=draw(iso_datetime_strategy),
        plan_llm_version="llama3:8b",
    )


@st.composite
def meal_plan_result_strategy(draw: st.DrawFn) -> MealPlanResult:
    payload = draw(meal_plan_payload_strategy())
    return MealPlanResult(
        schema_version="1.0.0",
        job_id=draw(st.uuids()),
        idempotency_key=draw(st.uuids()),
        plan_id=payload.plan_id,
        plan=payload,
        candidate_recipe_ids=draw(st.lists(st.uuids(), max_size=10)),
        plan_llm_version=payload.plan_llm_version,
        rag_retriever_version="bge-small-1.5",
        completed_at=draw(iso_datetime_strategy),
        duration_ms=draw(st.integers(min_value=0, max_value=600_000)),
        correlation_id=draw(st.uuids()),
    )


# ---------------------------------------------------------------------------
# Public DTOs
# ---------------------------------------------------------------------------


@st.composite
def recipe_detail_strategy(draw: st.DrawFn) -> RecipeDetail:
    return RecipeDetail(
        recipe_id=draw(st.uuids()),
        title=draw(st.text(min_size=1, max_size=80).filter(lambda s: s.strip() != "")),
        description=draw(st.one_of(st.none(), st.text(max_size=400))),
        ingredients=draw(st.lists(ingredient_strategy, min_size=1, max_size=10)),
        instructions=draw(st.lists(st.text(min_size=1, max_size=200), min_size=1, max_size=10)),
        cuisine=draw(st.lists(label_entry_strategy("cuisine", "1.0.0"), max_size=3)),
        course=draw(st.just([])),
        dietary=draw(st.lists(label_entry_strategy("diet", "1.0.0"), max_size=3)),
        season=draw(st.just([])),
        servings=draw(st.one_of(st.none(), st.integers(min_value=1, max_value=12))),
        cook_time_minutes=draw(st.one_of(st.none(), st.integers(min_value=0, max_value=600))),
        prep_time_minutes=draw(st.one_of(st.none(), st.integers(min_value=0, max_value=600))),
        overall_confidence=draw(st.floats(min_value=0.0, max_value=1.0, allow_nan=False, allow_infinity=False)),
        processing_status=draw(st.sampled_from(list(ProcessingStatus))),
        review_status=draw(st.sampled_from(list(ReviewStatus))),
        scan_image_paths=draw(st.lists(st.text(min_size=1, max_size=200), max_size=3)),
        created_at=draw(iso_datetime_strategy),
        updated_at=draw(iso_datetime_strategy),
    )


@st.composite
def meal_plan_strategy(draw: st.DrawFn) -> MealPlan:
    payload = draw(meal_plan_payload_strategy())
    return MealPlan(
        plan_id=payload.plan_id,
        request=payload.request,
        days=payload.days,
        shopping_list=payload.shopping_list,
        generated_at=payload.generated_at,
        plan_llm_version=payload.plan_llm_version,
    )


# ---------------------------------------------------------------------------
# Catalog used by reflective property tests
# ---------------------------------------------------------------------------

CROSS_PROCESS_STRATEGIES: dict[str, st.SearchStrategy] = {
    "ExtractionJob": extraction_job_strategy,
    "MealPlanJob": meal_plan_job_strategy(),
    "ExtractionResult": extraction_result_strategy(),
    "MealPlanResult": meal_plan_result_strategy(),
}


__all__ = [
    "CROSS_PROCESS_STRATEGIES",
    "confidence_report_strategy",
    "correlation_id_strategy",
    "extraction_job_strategy",
    "extraction_result_strategy",
    "ingredient_strategy",
    "iso_datetime_strategy",
    "kebab_case_strategy",
    "label_entry_strategy",
    "meal_plan_day_strategy",
    "meal_plan_job_strategy",
    "meal_plan_payload_strategy",
    "meal_plan_result_strategy",
    "meal_plan_strategy",
    "meal_slot_strategy",
    "partial_extracted_recipe_strategy",
    "plan_request_strategy",
    "recipe_detail_strategy",
    "semver_strategy",
    "shopping_list_strategy",
    "version_envelope_strategy",
]
