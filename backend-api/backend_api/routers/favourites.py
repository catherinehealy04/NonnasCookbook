from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from backend_api.db.models import UserOrm
from backend_api.db.session import get_session
from backend_api.services.auth_service import get_current_user
from backend_api.services.favourite_service import (
    add_favourite,
    list_favourites,
    remove_favourite,
)

router = APIRouter()


class FavouriteAddRequest(BaseModel):
    recipe_id: UUID


@router.get("/favourites")
async def list_favs(
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
    current_user: UserOrm = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    return await list_favourites(current_user.user_id, session, page, page_size)


@router.post("/favourites", status_code=201)
async def add_fav(
    body: FavouriteAddRequest,
    current_user: UserOrm = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    await add_favourite(body.recipe_id, current_user.user_id, session)
    return {"recipe_id": str(body.recipe_id)}


@router.delete("/favourites/{recipe_id}", status_code=204)
async def remove_fav(
    recipe_id: UUID,
    current_user: UserOrm = Depends(get_current_user),
    session: AsyncSession = Depends(get_session),
):
    await remove_favourite(recipe_id, current_user.user_id, session)
