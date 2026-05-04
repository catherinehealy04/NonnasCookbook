"""ExtractionResult + PartialExtractedRecipe (CP-Callback, FD §8 / §9).

PartialExtractedRecipe is IP-Internal and lives alongside its sole consumer
(ExtractionResult) per the code-generation plan; no other callback uses it.
"""
from __future__ import annotations

from datetime import datetime
from typing import Annotated
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, Strict, StrictInt, field_validator

from shared_contracts._internal.base_models import (
    CorrelatableMixin,
    CrossProcessModel,
)
from shared_contracts._internal.boundary import BoundaryKind
from shared_contracts._internal.caps import (
    DESCRIPTION_MAX,
    INGREDIENT_LIST_MAX,
    INSTRUCTION_LIST_MAX,
    INSTRUCTION_STEP_MAX,
    LABEL_LIST_MAX,
    TITLE_MAX,
)
from shared_contracts._internal.version import SchemaVersionStr
from shared_contracts.value_objects.confidence import ConfidenceReport
from shared_contracts.value_objects.ingredient import Ingredient
from shared_contracts.value_objects.label_entry import LabelEntry


class PartialExtractedRecipe(BaseModel):
    """Worker-emitted, admin-edited interim recipe (FD §9).

    Plain BaseModel — IP-Internal, embedded inside ExtractionResult; not a
    cross-process payload itself.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    title: str | None = Field(default=None, max_length=TITLE_MAX)
    description: str | None = Field(default=None, max_length=DESCRIPTION_MAX)
    ingredients: list[Ingredient] | None = Field(
        default=None, max_length=INGREDIENT_LIST_MAX
    )
    instructions: list[str] | None = Field(default=None, max_length=INSTRUCTION_LIST_MAX)
    cuisine: list[LabelEntry] | None = Field(default=None, max_length=LABEL_LIST_MAX)
    course: list[LabelEntry] | None = Field(default=None, max_length=LABEL_LIST_MAX)
    dietary: list[LabelEntry] | None = Field(default=None, max_length=LABEL_LIST_MAX)
    season: list[LabelEntry] | None = Field(default=None, max_length=LABEL_LIST_MAX)
    servings: Annotated[int, Strict()] | None = Field(default=None, ge=1)
    cook_time_minutes: Annotated[int, Strict()] | None = Field(default=None, ge=0)
    prep_time_minutes: Annotated[int, Strict()] | None = Field(default=None, ge=0)

    @field_validator("instructions")
    @classmethod
    def _instruction_steps_bounded(cls, v: list[str] | None) -> list[str] | None:
        if v is None:
            return None
        for step in v:
            if len(step) > INSTRUCTION_STEP_MAX:
                raise ValueError("instruction step exceeds INSTRUCTION_STEP_MAX")
        return v


class ExtractionResult(CrossProcessModel, CorrelatableMixin):
    """Worker → POST /internal/recipes/{recipe_id}/extraction-result."""

    _BOUNDARY = BoundaryKind.CP_CALLBACK

    schema_version: SchemaVersionStr
    job_id: UUID
    idempotency_key: UUID
    recipe_id: UUID
    extracted: PartialExtractedRecipe
    confidence: ConfidenceReport
    classifier_version: str
    extraction_llm_version: str
    completed_at: datetime
    duration_ms: StrictInt = Field(ge=0)
    correlation_id: UUID
