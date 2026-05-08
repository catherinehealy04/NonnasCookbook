"""Unit tests for OllamaCircuitBreaker state machine."""
import asyncio

import pytest

from extraction_worker.circuit_breaker import CircuitOpenError, OllamaCircuitBreaker


@pytest.fixture
def cb():
    return OllamaCircuitBreaker("test", failure_threshold=3, cooldown_seconds=60.0)


class TestCircuitBreakerStates:
    @pytest.mark.asyncio
    async def test_starts_closed(self, cb):
        assert cb.state == "CLOSED"
        assert await cb.allow_request() is True

    @pytest.mark.asyncio
    async def test_opens_after_threshold(self, cb):
        for _ in range(3):
            await cb.record_failure()
        assert cb.state == "OPEN"
        assert await cb.allow_request() is False

    @pytest.mark.asyncio
    async def test_success_resets_closed(self, cb):
        await cb.record_failure()
        await cb.record_failure()
        await cb.record_success()
        assert cb.state == "CLOSED"
        assert await cb.allow_request() is True

    @pytest.mark.asyncio
    async def test_half_open_after_cooldown(self):
        cb = OllamaCircuitBreaker("test", failure_threshold=1, cooldown_seconds=0.0)
        await cb.record_failure()
        assert cb.state == "OPEN"
        # With 0 cooldown, next allow_request transitions to HALF_OPEN
        result = await cb.allow_request()
        assert cb.state == "HALF_OPEN"
        assert result is True

    @pytest.mark.asyncio
    async def test_half_open_closes_on_success(self):
        cb = OllamaCircuitBreaker("test", failure_threshold=1, cooldown_seconds=0.0)
        await cb.record_failure()
        await cb.allow_request()  # → HALF_OPEN
        await cb.record_success()
        assert cb.state == "CLOSED"

    @pytest.mark.asyncio
    async def test_does_not_open_before_threshold(self, cb):
        await cb.record_failure()
        await cb.record_failure()
        assert cb.state == "CLOSED"
        assert await cb.allow_request() is True
