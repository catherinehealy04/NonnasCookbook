import asyncpg
import structlog
from redis import asyncio as aioredis

from backend_api.settings import get_settings

log = structlog.get_logger()


async def check_readiness() -> dict:
    """
    Active dependency probe (DP-U1-HEALTH-01, NFR-U1-REL-02).
    Uses a fresh asyncpg connection (outside the SQLAlchemy pool) so pool exhaustion
    does not mask a reachable DB. Redis PING via a short-timeout client.
    """
    settings = get_settings()
    db_status = "ok"
    redis_status = "ok"

    try:
        conn = await asyncpg.connect(settings.database_url_raw, timeout=2)
        await conn.fetchval("SELECT 1")
        await conn.close()
    except Exception as exc:
        log.warning("health_db_check_failed", error=str(exc))
        db_status = "error"

    try:
        client = aioredis.from_url(settings.redis_url, socket_connect_timeout=2)
        await client.ping()
        await client.aclose()
    except Exception as exc:
        log.warning("health_redis_check_failed", error=str(exc))
        redis_status = "error"

    overall = "ready" if db_status == "ok" and redis_status == "ok" else "not_ready"
    return {"status": overall, "db": db_status, "redis": redis_status}
