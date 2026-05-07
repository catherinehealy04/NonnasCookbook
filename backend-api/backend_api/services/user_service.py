import secrets
from datetime import datetime, timedelta, timezone
from uuid import UUID

import structlog
from fastapi import HTTPException, status
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from backend_api.db.models import AuditLogOrm, InvitationOrm, UserOrm
from backend_api.services.auth_service import hash_password

log = structlog.get_logger()


async def create_invitation(
    email: str,
    expires_in_days: int,
    created_by_user_id: UUID,
    session: AsyncSession,
) -> InvitationOrm:
    token = secrets.token_hex(32)
    expires_at = datetime.now(tz=timezone.utc) + timedelta(days=expires_in_days)
    now = datetime.now(tz=timezone.utc)
    invitation = InvitationOrm(
        token=token,
        email=email,
        created_by_user_id=created_by_user_id,
        expires_at=expires_at,
        created_at=now,
    )
    session.add(invitation)
    session.add(AuditLogOrm(
        entity_type="invitation",
        entity_id=invitation.invitation_id,
        user_id=created_by_user_id,
        action="invited",
        changes={"email": email},
        created_at=now,
    ))
    await session.commit()
    return invitation


async def register_user(
    token: str,
    username: str,
    password: str,
    session: AsyncSession,
) -> UserOrm:
    result = await session.execute(
        select(InvitationOrm).where(InvitationOrm.token == token)
    )
    invitation = result.scalar_one_or_none()
    if invitation is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid invitation token")
    now = datetime.now(tz=timezone.utc)
    if now > invitation.expires_at:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invitation token has expired")
    if invitation.used_by_user_id is not None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invitation token already used")

    user = UserOrm(
        email=invitation.email,
        username=username,
        password_hash=hash_password(password),
        role="VIEWER",  # BR-INV-04: new users always receive VIEWER role
        created_at=now,
        updated_at=now,
    )
    session.add(user)
    await session.flush()  # get user_id before updating invitation

    invitation.used_by_user_id = user.user_id
    session.add(AuditLogOrm(
        entity_type="user",
        entity_id=user.user_id,
        action="registered",
        created_at=now,
    ))
    await session.commit()
    log.info("user_registered", username=username, role="VIEWER")
    return user


async def get_user_profile(user_id: UUID, session: AsyncSession) -> UserOrm:
    result = await session.execute(select(UserOrm).where(UserOrm.user_id == user_id))
    user = result.scalar_one_or_none()
    if user is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="User not found")
    return user
