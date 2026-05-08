"""Unit tests for RetryCoordinator back-off and DLQ push."""
import asyncio
from unittest.mock import AsyncMock, patch

import pytest

from extraction_worker.consumer.retry_coordinator import (
    JobAttemptState,
    RetryCoordinator,
    RetryExhaustedError,
)


@pytest.fixture
def redis_mock():
    mock = AsyncMock()
    mock.lpush = AsyncMock()
    return mock


@pytest.fixture
def coordinator(redis_mock):
    return RetryCoordinator(redis_mock, dlq_key="extraction_dlq", max_retries=3)


class TestRetryCoordinator:
    @pytest.mark.asyncio
    async def test_sleeps_on_first_failure(self, coordinator):
        state = JobAttemptState()
        with patch("asyncio.sleep", new_callable=AsyncMock) as mock_sleep:
            await coordinator.handle_failure(
                state, "{}", "OCR_FAILURE", Exception("ocr error")
            )
            mock_sleep.assert_called_once()
            assert mock_sleep.call_args[0][0] == 5.0  # first back-off

    @pytest.mark.asyncio
    async def test_second_retry_uses_30s(self, coordinator):
        state = JobAttemptState()
        state.attempts = 1
        with patch("asyncio.sleep", new_callable=AsyncMock) as mock_sleep:
            await coordinator.handle_failure(
                state, "{}", "OCR_FAILURE", Exception("ocr error")
            )
            assert mock_sleep.call_args[0][0] == 30.0

    @pytest.mark.asyncio
    async def test_exhausted_raises_and_pushes_dlq(self, coordinator, redis_mock):
        state = JobAttemptState()
        state.attempts = 2  # will hit max on next failure
        with patch("asyncio.sleep", new_callable=AsyncMock):
            with pytest.raises(RetryExhaustedError):
                await coordinator.handle_failure(
                    state, "{}", "LLM_FAILURE", Exception("llm error")
                )
        redis_mock.lpush.assert_called_once()
        call_args = redis_mock.lpush.call_args[0]
        assert call_args[0] == "extraction_dlq"

    @pytest.mark.asyncio
    async def test_unknown_error_type_normalised(self, coordinator, redis_mock):
        state = JobAttemptState()
        state.attempts = 2
        with patch("asyncio.sleep", new_callable=AsyncMock):
            with pytest.raises(RetryExhaustedError):
                await coordinator.handle_failure(
                    state, "{}", "INVALID_TYPE", Exception("?")
                )
        import json
        dlq_payload = json.loads(redis_mock.lpush.call_args[0][1])
        assert dlq_payload["error_type"] == "UNKNOWN"

    def test_backoff_for_capped_at_max(self, coordinator):
        assert coordinator.backoff_for(0) == 5.0
        assert coordinator.backoff_for(1) == 30.0
        assert coordinator.backoff_for(2) == 120.0
        assert coordinator.backoff_for(99) == 120.0  # capped
