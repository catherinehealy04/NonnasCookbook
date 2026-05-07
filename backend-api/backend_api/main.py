from contextlib import asynccontextmanager

import structlog
from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from slowapi import Limiter, _rate_limit_exceeded_handler
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address

from shared_contracts.public.error import ErrorCode, ErrorResponse
from shared_contracts._internal.maps import ERROR_CODE_STATUS_MAP, HTTP_STATUS_TO_ERROR_CODE

from backend_api.clients.redis_client import close_redis, init_redis
from backend_api.logging_config import configure_logging
from backend_api.middleware.body_size import BodySizeMiddleware
from backend_api.middleware.request_id import RequestIdMiddleware
from backend_api.middleware.security_headers import SecurityHeadersMiddleware
from backend_api.routers import auth, favourites, health, meal_plans, recipes, users
from backend_api.routers.internal import meal_plans as internal_meal_plans
from backend_api.routers.internal import recipes as internal_recipes
from backend_api.settings import get_settings


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    configure_logging(settings.log_format, settings.log_level)
    await init_redis(settings.redis_url)
    yield
    await close_redis()


def create_app() -> FastAPI:
    settings = get_settings()

    app = FastAPI(
        title="NonnasCookbook API",
        version="0.1.0",
        lifespan=lifespan,
        docs_url="/api/docs",
        redoc_url=None,
    )

    # Rate limiter (IP-keyed, DP-U1-RL-01)
    limiter = Limiter(key_func=get_remote_address)
    app.state.limiter = limiter
    app.add_exception_handler(RateLimitExceeded, _rate_limit_exceeded_handler)

    # Middleware — LIFO: last added = outermost (DP-U1-MID-01)
    app.add_middleware(BodySizeMiddleware, max_bytes=settings.max_payload_bytes)
    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PATCH", "DELETE", "OPTIONS"],
        allow_headers=["Authorization", "Content-Type", "X-Request-ID"],
    )
    app.add_middleware(RequestIdMiddleware)
    app.add_middleware(SecurityHeadersMiddleware)

    # Exception handlers (DP-U1-ERR-01)
    @app.exception_handler(RequestValidationError)
    async def validation_exception_handler(request: Request, exc: RequestValidationError):
        return JSONResponse(
            status_code=422,
            content=ErrorResponse(
                code=ErrorCode.VALIDATION_ERROR,
                message="Request validation failed",
                details={"errors": exc.errors()},
                request_id=structlog.contextvars.get_contextvars().get("request_id", ""),
            ).model_dump(mode="json"),
        )

    @app.exception_handler(HTTPException)
    async def http_exception_handler(request: Request, exc: HTTPException):
        code = HTTP_STATUS_TO_ERROR_CODE.get(exc.status_code, ErrorCode.INTERNAL_ERROR)
        return JSONResponse(
            status_code=exc.status_code,
            content=ErrorResponse(
                code=code,
                message=str(exc.detail),
                details=None,
                request_id=structlog.contextvars.get_contextvars().get("request_id", ""),
            ).model_dump(mode="json"),
        )

    @app.exception_handler(Exception)
    async def generic_exception_handler(request: Request, exc: Exception):
        log = structlog.get_logger()
        log.exception("unhandled_exception", exc_info=exc)
        return JSONResponse(
            status_code=500,
            content=ErrorResponse(
                code=ErrorCode.INTERNAL_ERROR,
                message="An internal error occurred",
                details=None,
                request_id=structlog.contextvars.get_contextvars().get("request_id", ""),
            ).model_dump(mode="json"),
        )

    # Public routers
    app.include_router(health.router, tags=["health"])
    app.include_router(auth.router, prefix="/api", tags=["auth"])
    app.include_router(users.router, prefix="/api", tags=["users"])
    app.include_router(recipes.router, prefix="/api", tags=["recipes"])
    app.include_router(favourites.router, prefix="/api", tags=["favourites"])
    app.include_router(meal_plans.router, prefix="/api", tags=["meal-plans"])

    # Internal routers (X-Internal-Token auth)
    app.include_router(internal_recipes.router, prefix="/internal", tags=["internal"])
    app.include_router(internal_meal_plans.router, prefix="/internal", tags=["internal"])

    return app


app = create_app()
