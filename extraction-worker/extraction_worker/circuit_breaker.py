"""OllamaCircuitBreaker — CLOSED/OPEN/HALF_OPEN state machine (DP-U2-CB-01)."""
from __future__ import annotations

import asyncio
import time

import structlog

log = structlog.get_logger(__name__)


class CircuitOpenError(Exception):
    """Raised when a request is rejected because the circuit is OPEN."""


class OllamaCircuitBreaker:
    """Prevents repeated Ollama calls during an outage.

    Two independent instances are created in main.py: one for the extraction
    LLM and one for the embedding model.
    """

    def __init__(self, name: str, failure_threshold: int, cooldown_seconds: float) -> None:
        self.name = name
        self.failure_threshold = failure_threshold
        self.cooldown_seconds = cooldown_seconds
        self._failures = 0
        self._state = "CLOSED"
        self._opened_at: float | None = None
        self._lock = asyncio.Lock()

    async def allow_request(self) -> bool:
        async with self._lock:
            if self._state == "CLOSED":
                return True
            if self._state == "OPEN":
                if (
                    self._opened_at is not None
                    and time.monotonic() - self._opened_at >= self.cooldown_seconds
                ):
                    self._state = "HALF_OPEN"
                    log.warning("circuit_breaker_half_open", name=self.name)
                    return True
                return False
            return True  # HALF_OPEN: allow one probe

    async def record_success(self) -> None:
        async with self._lock:
            if self._state != "CLOSED":
                log.info("circuit_breaker_closed", name=self.name)
            self._failures = 0
            self._state = "CLOSED"
            self._opened_at = None

    async def record_failure(self) -> None:
        async with self._lock:
            self._failures += 1
            if self._failures >= self.failure_threshold and self._state != "OPEN":
                self._state = "OPEN"
                self._opened_at = time.monotonic()
                log.warning(
                    "circuit_breaker_opened",
                    name=self.name,
                    failures=self._failures,
                )

    @property
    def state(self) -> str:
        return self._state
