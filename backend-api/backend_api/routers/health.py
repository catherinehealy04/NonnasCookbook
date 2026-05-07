from fastapi import APIRouter
from fastapi.responses import JSONResponse

from backend_api.services.health_service import check_readiness

router = APIRouter()


@router.get("/health/live")
async def liveness():
    """Liveness probe — process is alive (DP-U1-HEALTH-01)."""
    return {"status": "alive"}


@router.get("/health/ready")
async def readiness():
    """Readiness probe — DB and Redis reachable via fresh connections (DP-U1-HEALTH-01)."""
    result = await check_readiness()
    status_code = 200 if result["status"] == "ready" else 503
    return JSONResponse(status_code=status_code, content=result)
