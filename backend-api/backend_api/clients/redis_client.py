from collections.abc import AsyncGenerator

import redis.asyncio as aioredis
from fastapi import Depends

_redis_client: aioredis.Redis | None = None


async def init_redis(redis_url: str) -> None:
    global _redis_client
    _redis_client = aioredis.from_url(redis_url, decode_responses=True)


async def close_redis() -> None:
    global _redis_client
    if _redis_client is not None:
        await _redis_client.aclose()
        _redis_client = None


def get_redis() -> aioredis.Redis:
    if _redis_client is None:
        raise RuntimeError("Redis client not initialised — call init_redis() in lifespan")
    return _redis_client


async def enqueue_job(queue_name: str, payload_json: str) -> None:
    """Push a JSON-serialised job payload to the left of the Redis list (LPUSH)."""
    client = get_redis()
    await client.lpush(queue_name, payload_json)
