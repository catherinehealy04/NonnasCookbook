"""Public recipe DTOs + Recipe (IP-Internal canonical form, FD §7 / §9)."""
from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Annotated
from uuid import UUID

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    Strict,
    field_validator,
    model_validator,
)

from shared_contracts._internal.base_models import PublicAPIModel
from shared_contracts._internal.boundary import BoundaryKind
from shared_contracts._internal.caps import (
    DESCRIPTION_MAX,
    INGREDIENT_LIST_MAX,
    INSTRUCTION_LIST_MAX,
    INSTRUCTION_STEP_MAX,
    LABEL_LIST_MAX,
    TITLE_MAX,
    URL_MAX,
)
from shared_contracts.value_objects.confidence import ConfidenceLevel
from shared_contracts.value_objects.ingredient import Ingredient
from shared_contracts.value_objects.label_entry import LabelEntry


class ProcessingStatus(StrEnum):
    PENDING = "PENDING"
    IN_PROGRESS = "IN_PROGRESS"
    AWAITING_REVIEW = "AWAITING_REVIEW"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"
    FAILED = "FAILED"


class ReviewStatus(StrEnum):
    UNREVIEWED = "UNREVIEWED"
    IN_REVIEW = "IN_REVIEW"
    EDITED = "EDITED"
    APPROVED = "APPROVED"
    REJECTED = "REJECTED"


def _non_empty_strip(v: str) -> str:
    if not v.strip():
        raise ValueError("must be non-empty after strip()")
    return v


class RecipeSummary(PublicAPIModel):
    """List/grid view shape (FD §7)."""

    _BOUNDARY = BoundaryKind.CP_PUBLIC

    recipe_id: UUID
    title: str = Field(min_length=1, max_length=TITLE_MAX)
    cover_image_path: str | None = Field(default=None, max_length=URL_MAX)
    cuisine: list[LabelEntry] = Field(default_factory=list, max_length=LABEL_LIST_MAX)
    course: list[LabelEntry] = Field(default_factory=list, max_length=LABEL_LIST_MAX)
    dietary: list[LabelEntry] = Field(default_factory=list, max_length=LABEL_LIST_MAX)
    season: list[LabelEntry] = Field(default_factory=list, max_length=LABEL_LIST_MAX)
    overall_confidence: float = Field(ge=0.0, le=1.0)
    confidence_level: ConfidenceLevel
    processing_status: ProcessingStatus

    @field_validator("title")
    @classmethod
    def _title_non_empty(cls, v: str) -> str:
        return _non_empty_strip(v)


class RecipeDetail(PublicAPIModel):
    """Full recipe shape for the detail page + admin review (FD §7)."""

    _BOUNDARY = BoundaryKind.CP_PUBLIC

    recipe_id: UUID
    title: str = Field(min_length=1, max_length=TITLE_MAX)
    description: str | None = Field(default=None, max_length=DESCRIPTION_MAX)
    ingredients: list[Ingredient] = Field(min_length=1, max_length=INGREDIENT_LIST_MAX)
    instructions: list[str] = Field(min_length=1, max_length=INSTRUCTION_LIST_MAX)
    cuisine: list[LabelEntry] = Field(default_factory=list, max_length=LABEL_LIST_MAX)
    course: list[LabelEntry] = Field(default_factory=list, max_length=LABEL_LIST_MAX)
    dietary: list[LabelEntry] = Field(default_factory=list, max_length=LABEL_LIST_MAX)
    season: list[LabelEntry] = Field(default_factory=list, max_length=LABEL_LIST_MAX)
    servings: Annotated[int, Strict()] | None = Field(default=None, ge=1)
    cook_time_minutes: Annotated[int, Strict()] | None = Field(default=None, ge=0)
    prep_time_minutes: Annotated[int, Strict()] | None = Field(default=None, ge=0)
    overall_confidence: float = Field(ge=0.0, le=1.0)
    processing_status: ProcessingStatus
    review_status: ReviewStatus
    scan_image_paths: list[str] = Field(default_factory=list, max_length=20)
    created_at: datetime
    updated_at: datetime

    @field_validator("title")
    @classmethod
    def _title_non_empty(cls, v: str) -> str:
        return _non_empty_strip(v)

    @field_validator("instructions")
    @classmethod
    def _instructions_bounded(cls, v: list[str]) -> list[str]:
        for step in v:
            if len(step) > INSTRUCTION_STEP_MAX:
                raise ValueError("instruction step exceeds INSTRUCTION_STEP_MAX")
        return v


class Recipe(BaseModel):
    """Canonical post-approval shape (IP-Internal, FD §9, BR-REC-01..05).

    Sole construction site is U1's C-06 Review Workflow. Workers MUST NOT
    instantiate this directly — see the consumer-side import policy noted in
    `domain-entities.md` Section 12.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    recipe_id: UUID
    title: str = Field(min_length=1, max_length=TITLE_MAX)
    description: str | None = Field(default=None, max_length=DESCRIPTION_MAX)
    ingredients: list[Ingredient] = Field(min_length=1, max_length=INGREDIENT_LIST_MAX)
    instructions: list[str] = Field(min_length=1, max_length=INSTRUCTION_LIST_MAX)
    cuisine: list[LabelEntry] = Field(default_factory=list, max_length=LABEL_LIST_MAX)
    course: list[LabelEntry] = Field(default_factory=list, max_length=LABEL_LIST_MAX)
    dietary: list[LabelEntry] = Field(default_factory=list, max_length=LABEL_LIST_MAX)
    season: list[LabelEntry] = Field(default_factory=list, max_length=LABEL_LIST_MAX)
    servings: Annotated[int, Strict()] | None = Field(default=None, ge=1)
    cook_time_minutes: Annotated[int, Strict()] | None = Field(default=None, ge=0)
    prep_time_minutes: Annotated[int, Strict()] | None = Field(default=None, ge=0)
    created_at: datetime
    approved_at: datetime
    approved_by_user_id: UUID

    @field_validator("title")
    @classmethod
    def _title_non_empty(cls, v: str) -> str:
        return _non_empty_strip(v)

    @field_validator("instructions")
    @classmethod
    def _instructions_bounded(cls, v: list[str]) -> list[str]:
        for step in v:
            if len(step) > INSTRUCTION_STEP_MAX:
                raise ValueError("instruction step exceeds INSTRUCTION_STEP_MAX")
        return v

    @model_validator(mode="after")
    def _approval_after_creation(self) -> "Recipe":
        if self.approved_at < self.created_at:
            raise ValueError("approved_at must be >= created_at (BR-REC-04)")
        return self
