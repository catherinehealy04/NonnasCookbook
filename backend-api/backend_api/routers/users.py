from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, EmailStr, field_validator
from sqlalchemy.ext.asyncio import AsyncSession

from backend_api.db.models import UserOrm
from backend_api.db.session import get_session
from backend_api.services.auth_service import get_current_user, require_admin
from backend_api.services.user_service import create_invitation, get_user_profile, register_user

router = APIRouter()


class RegisterRequest(BaseModel):
    username: str
    password: str

    @field_validator("username")
    @classmethod
    def validate_username(cls, v: str) -> str:
        import re
        if not re.match(r"^[a-zA-Z0-9_]{3,50}$", v):
            raise ValueError("Username must be 3-50 chars, alphanumeric or underscore")
        return v

    @field_validator("password")
    @classmethod
    def validate_password(cls, v: str) -> str:
        if len(v) < 8:
            raise ValueError("Password must be at least 8 characters")
        return v


class InvitationCreateRequest(BaseModel):
    email: str
    expires_in_days: int = 7


@router.post("/register", status_code=201)
async def register(
    token: str = Query(...),
    body: RegisterRequest = ...,
    session: AsyncSession = Depends(get_session),
):
    user = await register_user(token, body.username, body.password, session)
    return {"user_id": str(user.user_id), "username": user.username, "role": user.role}


@router.get("/users/me")
async def get_me(current_user: UserOrm = Depends(get_current_user)):
    return {
        "user_id": str(current_user.user_id),
        "email": current_user.email,
        "username": current_user.username,
        "role": current_user.role,
        "created_at": current_user.created_at.isoformat(),
    }


@router.post("/invitations", status_code=201)
async def create_invitation_endpoint(
    body: InvitationCreateRequest,
    admin: UserOrm = Depends(require_admin),
    session: AsyncSession = Depends(get_session),
):
    invitation = await create_invitation(
        email=body.email,
        expires_in_days=body.expires_in_days,
        created_by_user_id=admin.user_id,
        session=session,
    )
    return {
        "invitation_id": str(invitation.invitation_id),
        "token": invitation.token,
        "email": invitation.email,
        "invite_url_path": f"/register?token={invitation.token}",
        "expires_at": invitation.expires_at.isoformat(),
        "created_at": invitation.created_at.isoformat(),
    }
