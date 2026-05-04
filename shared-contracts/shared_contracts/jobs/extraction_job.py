"""ExtractionJob — Worker → enqueue payload (CP-Queue, FD §6)."""
from __future__ import annotations

from datetime import datetime
from uuid import UUID

from pydantic import Field, StrictInt

from shared_contracts._internal.base_models import (
    CorrelatableMixin,
    CrossProcessModel,
)
from shared_contracts._internal.boundary import BoundaryKind
from shared_contracts._internal.version import SchemaVersionStr


class ExtractionJob(CrossProcessModel, CorrelatableMixin):
    _BOUNDARY = BoundaryKind.CP_QUEUE

    schema_version: SchemaVersionStr
    job_id: UUID
    idempotency_key: UUID
    recipe_id: UUID
    scan_paths: list[str] = Field(min_length=1, max_length=20)
    requested_by_user_id: UUID
    requested_at: datetime
    attempt: StrictInt = Field(ge=1)
    correlation_id: UUID
