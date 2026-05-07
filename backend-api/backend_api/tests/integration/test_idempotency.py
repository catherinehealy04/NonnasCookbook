"""PBT-U1-05 (real DB): idempotency deduplication under real transaction semantics."""
import asyncio
from datetime import datetime, timezone
from uuid import uuid4

import pytest

from backend_api.domain.idempotency import IdempotencyGuard
from backend_api.exceptions import IdempotencyConflictError


async def test_single_delivery_inserts_one_row(session):
    key = uuid4()
    guard = IdempotencyGuard(session)
    async with session.begin():
        await guard.check_and_reserve(
            idempotency_key=key,
            target_id=uuid4(),
            callback_type="extraction_result",
            payload_bytes=b"payload",
        )
    # Second call in a new transaction should raise
    async with session.begin():
        with pytest.raises(IdempotencyConflictError):
            await guard.check_and_reserve(
                idempotency_key=key,
                target_id=uuid4(),
                callback_type="extraction_result",
                payload_bytes=b"payload",
            )


async def test_concurrent_duplicate_delivery_serialised(session_factory):
    """Two concurrent tasks with the same idempotency key — only one succeeds."""
    key = uuid4()
    target = uuid4()
    results = []

    async def attempt():
        async with session_factory() as s:
            guard = IdempotencyGuard(s)
            try:
                async with s.begin():
                    await guard.check_and_reserve(
                        idempotency_key=key,
                        target_id=target,
                        callback_type="extraction_result",
                        payload_bytes=b"concurrent",
                    )
                results.append("success")
            except (IdempotencyConflictError, Exception):
                results.append("conflict")

    await asyncio.gather(attempt(), attempt())
    successes = results.count("success")
    assert successes == 1, f"Expected exactly 1 success, got {successes}; results: {results}"
