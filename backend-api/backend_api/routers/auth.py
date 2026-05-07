import structlog
from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from backend_api.db.models import UserOrm
from backend_api.db.session import get_session
from backend_api.services.auth_service import create_access_token, verify_password
from backend_api.settings import get_settings

router = APIRouter()
log = structlog.get_logger()


class LoginRequest(BaseModel):
    email: str
    password: str


@router.post("/auth/login")
async def login(
    request: Request,
    body: LoginRequest,
    session: AsyncSession = Depends(get_session),
):
    settings = get_settings()
    # Apply rate limit (DP-U1-RL-01) — decorator applied in main.py via app.state.limiter
    limiter = request.app.state.limiter
    await limiter._check_request_limit(request, login, "5/15minutes")

    result = await session.execute(select(UserOrm).where(UserOrm.email == body.email))
    user = result.scalar_one_or_none()
    if user is None or not verify_password(body.password, user.password_hash):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")

    token, expires_at = create_access_token(user.user_id, user.role)
    log.info("user_logged_in", user_id=str(user.user_id), role=user.role)
    return {"access_token": token, "token_type": "Bearer", "expires_at": expires_at.isoformat()}


@router.post("/auth/logout", status_code=204)
async def logout():
    # Stateless JWT: client discards the token. Logged for audit trail.
    log.info("user_logged_out")
