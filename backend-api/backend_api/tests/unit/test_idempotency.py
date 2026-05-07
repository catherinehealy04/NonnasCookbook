"""Unit test: IdempotencyGuard happy-path (mocked session).
Real transaction/concurrency behavior is tested in integration/test_idempotency.py.
"""
from datetime import datetime, timezone
from unittest.mock import AsyncMock, MagicMock
from uuid import uuid4

import pytest

from backend_api.domain.idempotency import IdempotencyGuard
from backend_api.exceptions import IdempotencyConflictError


@pytest.fixture
def mock_session():
    session = AsyncMock()
    session.add = MagicMock()
    return session


async def test_new_key_inserts_row(mock_session):
    """First delivery: no existing row → inserts JobResultOrm."""
    mock_session.execute.return_value.scalar_one_or_none.return_value = None
    guard = IdempotencyGuard(mock_session)
    await guard.check_and_reserve(
        idempotency_key=uuid4(),
        target_id=uuid4(),
        callback_type="extraction_result",
        payload_bytes=b"test",
    )
    mock_session.add.assert_called_once()


async def test_duplicate_key_raises(mock_session):
    """Duplicate delivery: existing row → raises IdempotencyConflictError."""
    existing = MagicMock()
    existing.created_at = datetime.now(tz=timezone.utc)
    mock_session.execute.return_value.scalar_one_or_none.return_value = existing
    guard = IdempotencyGuard(mock_session)
    with pytest.raises(IdempotencyConflictError) as exc_info:
        await guard.check_and_reserve(
            idempotency_key=uuid4(),
            target_id=uuid4(),
            callback_type="extraction_result",
            payload_bytes=b"test",
        )
    assert exc_info.value.original_created_at == existing.created_at
    mock_session.add.assert_not_called()
