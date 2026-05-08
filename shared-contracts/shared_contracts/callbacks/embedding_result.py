"""EmbeddingResult — embedding delivery callback (CP-Callback).

Delivered by U2 to POST /internal/recipes/{recipe_id}/embedding
after the embedding_refresh pipeline completes.
"""
from __future__ import annotations

from uuid import UUID

from pydantic import Field, field_validator

from shared_contracts._internal.base_models import (
    CorrelatableMixin,
    CrossProcessModel,
)
from shared_contracts._internal.boundary import BoundaryKind
from shared_contracts._internal.version import SchemaVersionStr

EMBEDDING_DIM = 768


class EmbeddingResult(CrossProcessModel, CorrelatableMixin):
    """U2 → POST /internal/recipes/{recipe_id}/embedding."""

    _BOUNDARY = BoundaryKind.CP_CALLBACK

    schema_version: SchemaVersionStr
    job_id: UUID
    recipe_id: UUID
    embedding: list[float] = Field(min_length=EMBEDDING_DIM, max_length=EMBEDDING_DIM)
    model_version: str
    correlation_id: UUID

    @field_validator("embedding")
    @classmethod
    def _check_dim(cls, v: list[float]) -> list[float]:
        if len(v) != EMBEDDING_DIM:
            raise ValueError(
                f"embedding must be exactly {EMBEDDING_DIM} dimensions; got {len(v)}"
            )
        return v
