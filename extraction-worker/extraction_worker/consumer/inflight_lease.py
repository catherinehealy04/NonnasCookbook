"""InFlightLeaseManager — BLMOVE in-flight lease + startup recovery (DP-U2-LEASE-01)."""
from __future__ import annotations

import asyncio
import os
import socket

import structlog
from redis.asyncio import Redis

log = structlog.get_logger(__name__)


class InFlightLeaseManager:
    """Manages the queue → inflight → ack/requeue lifecycle for one queue pair.

    Parameterised so the same class serves both extraction and embedding_refresh.
    """

    def __init__(
        self,
        redis: Redis,
        queue: str,
        inflight: str,
        recovery_lock_key: str,
        recovery_lock_ttl: int = 30,
    ) -> None:
        self._redis = redis
        self._queue = queue
        self._inflight = inflight
        self._recovery_lock_key = recovery_lock_key
        self._recovery_lock_ttl = recovery_lock_ttl

    async def recover(self) -> None:
        """On startup: move any abandoned inflight jobs back to the work queue.

        Uses a Redis NX lock so only one replica runs recovery at a time.
        """
        instance_id = f"{socket.gethostname()}:{os.getpid()}"
        acquired = await self._redis.set(
            self._recovery_lock_key,
            instance_id,
            nx=True,
            ex=self._recovery_lock_ttl,
        )
        if not acquired:
            log.info(
                "inflight_recovery_skipped_lock_held",
                queue=self._queue,
            )
            await asyncio.sleep(2)
            return
        try:
            recovered = 0
            while True:
                job = await self._redis.rpoplpush(self._inflight, self._queue)
                if job is None:
                    break
                recovered += 1
            if recovered:
                log.warning(
                    "startup_recovery_complete",
                    queue=self._queue,
                    recovered=recovered,
                )
        finally:
            await self._redis.delete(self._recovery_lock_key)

    async def dequeue(self, timeout: float = 2.0) -> str | None:
        """Atomically pop from work queue into inflight list (BLMOVE)."""
        result = await self._redis.blmove(
            self._queue, self._inflight, "LEFT", "RIGHT", timeout=timeout
        )
        if result is None:
            return None
        return result.decode() if isinstance(result, bytes) else result

    async def acknowledge(self, job_json: str) -> None:
        """Remove job from inflight after successful completion or DLQ push."""
        await self._redis.lrem(self._inflight, 1, job_json)

    async def requeue(self, job_json: str) -> None:
        """Move job from inflight back to the front of the work queue (SIGTERM drain)."""
        await self._redis.lrem(self._inflight, 1, job_json)
        await self._redis.lpush(self._queue, job_json)
        log.warning("job_requeued", queue=self._queue)
