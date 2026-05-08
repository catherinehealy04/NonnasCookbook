"""RetryCoordinator — per-job retry back-off + DLQ push (BR-U2-RETRY-01..05)."""
from __future__ import annotations

import asyncio
import dataclasses
import json
import traceback
from datetime import datetime, timezone
from uuid import UUID

import structlog
from redis.asyncio import Redis

from extraction_worker.metrics import dlq_counter

log = structlog.get_logger(__name__)

_BACKOFF_DELAYS = (5.0, 30.0, 120.0)

VALID_ERROR_TYPES = frozenset(
    {
        "MALFORMED_PAYLOAD",
        "OCR_FAILURE",
        "LLM_FAILURE",
        "CLASSIFICATION_FAILURE",
        "EMBEDDING_FAILURE",
        "CALLBACK_FAILURE",
        "UNKNOWN",
    }
)


class RetryExhaustedError(Exception):
    """Raised when all retries are exhausted — consumer should move on."""


@dataclasses.dataclass
class JobAttemptState:
    attempts: int = 0


class RetryCoordinator:
    def __init__(self, redis: Redis, dlq_key: str, max_retries: int) -> None:
        self._redis = redis
        self._dlq_key = dlq_key
        self._max_retries = max_retries

    def backoff_for(self, attempt: int) -> float:
        """Return the back-off delay for the given attempt index (0-based)."""
        idx = min(attempt, len(_BACKOFF_DELAYS) - 1)
        return _BACKOFF_DELAYS[idx]

    async def handle_failure(
        self,
        state: JobAttemptState,
        job_json: str,
        error_type: str,
        exc: Exception,
        recipe_id: UUID | None = None,
        job_id: UUID | None = None,
        computed_extraction: dict | None = None,
        computed_embedding: list[float] | None = None,
    ) -> None:
        """Increment attempt counter; sleep or push to DLQ and raise RetryExhaustedError."""
        if error_type not in VALID_ERROR_TYPES:
            error_type = "UNKNOWN"

        state.attempts += 1
        log.warning(
            "job_attempt_failed",
            error_type=error_type,
            attempt=state.attempts,
            max_retries=self._max_retries,
        )

        if state.attempts < self._max_retries:
            delay = self.backoff_for(state.attempts - 1)
            log.info("job_retrying", delay=delay)
            await asyncio.sleep(delay)
            return

        # Retries exhausted — push to DLQ
        dlq_entry = {
            "job_id": str(job_id) if job_id else None,
            "recipe_id": str(recipe_id) if recipe_id else None,
            "error_type": error_type,
            "error_message": str(exc),
            "traceback": traceback.format_exc(),
            "attempt_count": state.attempts,
            "failed_at": datetime.now(timezone.utc).isoformat(),
            "computed_extraction": computed_extraction,
            "computed_embedding": computed_embedding,
        }
        await self._redis.lpush(self._dlq_key, json.dumps(dlq_entry))
        dlq_counter.labels(error_type=error_type, queue=self._dlq_key).inc()
        log.critical(
            "job_sent_to_dlq",
            error_type=error_type,
            dlq=self._dlq_key,
            attempts=state.attempts,
        )
        raise RetryExhaustedError(error_type) from exc
