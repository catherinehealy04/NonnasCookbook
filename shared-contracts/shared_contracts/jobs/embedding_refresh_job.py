"""EmbeddingRefreshJob — post-approval embedding trigger payload (CP-Queue).

Enqueued by U1 after admin approval. Consumed by U2 embedding_refresh pipeline.
"""
from __future__ import annotations

from uuid import UUID

from shared_contracts._internal.base_models import (
    CorrelatableMixin,
    CrossProcessModel,
)
from shared_contracts._internal.boundary import BoundaryKind
from shared_contracts._internal.version import SchemaVersionStr


class EmbeddingRefreshJob(CrossProcessModel, CorrelatableMixin):
    _BOUNDARY = BoundaryKind.CP_QUEUE

    schema_version: SchemaVersionStr
    job_id: UUID
    recipe_id: UUID
    correlation_id: UUID
