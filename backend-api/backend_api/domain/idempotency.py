from datetime import datetime, timezone
from hashlib import sha256
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend_api.db.models import JobResultOrm
from backend_api.exceptions import IdempotencyConflictError


class IdempotencyGuard:
    """
    Idempotency enforcement for /internal/* callbacks (DP-U1-IDEM-01).

    Must be called within an open transaction (session.begin()).
    Uses SELECT FOR UPDATE to serialise concurrent duplicate deliveries.
    """

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def check_and_reserve(
        self,
        idempotency_key: UUID,
        target_id: UUID,
        callback_type: str,
        payload_bytes: bytes,
    ) -> None:
        """
        Check for a duplicate key. If not seen, insert a job_results row within
        the caller's transaction. Raises IdempotencyConflictError on duplicate.
        """
        result = await self._session.execute(
            select(JobResultOrm)
            .where(JobResultOrm.idempotency_key == idempotency_key)
            .with_for_update()
        )
        existing = result.scalar_one_or_none()
        if existing is not None:
            raise IdempotencyConflictError(original_created_at=existing.created_at)

        response_hash = sha256(payload_bytes).hexdigest()
        self._session.add(JobResultOrm(
            idempotency_key=idempotency_key,
            target_id=target_id,
            callback_type=callback_type,
            response_hash=response_hash,
            created_at=datetime.now(tz=timezone.utc),
        ))
        # Caller must commit the transaction after processing the callback
