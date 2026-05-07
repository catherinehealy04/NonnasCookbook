from uuid import UUID

from fastapi import APIRouter, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession

from backend_api.db.models import UserOrm
from backend_api.db.session import get_session
from backend_api.services.auth_service import get_current_user
from backend_api.services.meal_plan_service import (
    create_meal_plan,
    get_meal_plan,
    list_meal_plans,
)

router = APIRouter()


@router.post("/meal-plans", status_code=202)
async def create_plan(
    body: dict,
    current_user: UserOrm = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    return await create_meal_plan(current_user.user_id, body, session)


@router.get("/meal-plans")
async def list_plans(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    current_user: UserOrm = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    return await list_meal_plans(current_user.user_id, session, page, page_size)


@router.get("/meal-plans/{plan_id}")
async def get_plan(
    plan_id: UUID,
    current_user: UserOrm = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    return await get_meal_plan(plan_id, current_user.user_id, session)
