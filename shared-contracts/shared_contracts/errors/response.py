"""ErrorResponse model (LC-U0-04, DP-U0-ERR-02, BR-ERR-01..03)."""
from __future__ import annotations

from typing import Any

from shared_contracts._internal.base_models import PublicAPIModel
from shared_contracts._internal.boundary import BoundaryKind
from shared_contracts.errors.codes import ErrorCode


class ErrorResponse(PublicAPIModel):
    """The single error shape every U1 endpoint emits (BR-ERR-01).

    `request_id` is echoed from the inbound `X-Request-ID` header (BR-ERR-03).
    For job-related failures, U1 SHOULD include `correlation_id` inside
    `details`, not as a top-level field — many public requests have no job.
    """

    _BOUNDARY = BoundaryKind.CP_PUBLIC

    code: ErrorCode
    message: str
    request_id: str
    details: dict[str, Any] | None = None
