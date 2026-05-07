from datetime import datetime, timezone
from math import ceil
from uuid import UUID

import structlog
from fastapi import HTTPException, status
from sqlalchemy import delete, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from backend_api.db.models import FavouriteOrm, RecipeOrm
from backend_api.db.query_builder import RecipeQueryBuilder

log = structlog.get_logger()


async def add_favourite(recipe_id: UUID, user_id: UUID, session: AsyncSession) -> None:
    """BR-FAV-01: only APPROVED, non-deleted recipes can be favourited."""
    result = await session.execute(
        select(RecipeOrm.processing_status, RecipeOrm.deleted_at)
        .where(RecipeOrm.recipe_id == recipe_id)
    )
    row = result.one_or_none()
    if row is None or row.processing_status != "APPROVED" or row.deleted_at is not None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Recipe is not available for favouriting",
        )
    now = datetime.now(tz=timezone.utc)
    stmt = (
        insert(FavouriteOrm)
        .values(user_id=user_id, recipe_id=recipe_id, created_at=now)
        .on_conflict_do_nothing(constraint="uq_favourites_user_recipe")  # BR-FAV-02
    )
    await session.execute(stmt)
    await session.commit()


async def remove_favourite(recipe_id: UUID, user_id: UUID, session: AsyncSession) -> None:
    """BR-FAV-03: silently accepted if no favourite row exists."""
    await session.execute(
        delete(FavouriteOrm).where(FavouriteOrm.user_id == user_id, FavouriteOrm.recipe_id == recipe_id)
    )
    await session.commit()


async def list_favourites(user_id: UUID, session: AsyncSession, page: int = 1, page_size: int = 20) -> dict:
    from sqlalchemy.orm import aliased
    from sqlalchemy import and_, case
    fav_alias = aliased(FavouriteOrm)
    stmt = (
        select(
            RecipeOrm,
            case((fav_alias.favourite_id.isnot(None), True), else_=False).label("is_favourited"),
        )
        .join(FavouriteOrm, and_(FavouriteOrm.recipe_id == RecipeOrm.recipe_id, FavouriteOrm.user_id == user_id))
        .outerjoin(fav_alias, and_(fav_alias.recipe_id == RecipeOrm.recipe_id, fav_alias.user_id == user_id))
        .where(RecipeOrm.processing_status == "APPROVED", RecipeOrm.deleted_at.is_(None))
        .order_by(FavouriteOrm.created_at.desc())
    )
    total_stmt = select(func.count()).select_from(
        select(FavouriteOrm.favourite_id)
        .join(RecipeOrm, and_(RecipeOrm.recipe_id == FavouriteOrm.recipe_id, RecipeOrm.processing_status == "APPROVED", RecipeOrm.deleted_at.is_(None)))
        .where(FavouriteOrm.user_id == user_id)
        .subquery()
    )
    total = (await session.execute(total_stmt)).scalar_one()
    rows = (await session.execute(stmt.limit(page_size).offset((page - 1) * page_size))).all()
    return {
        "items": rows,
        "total_count": total,
        "page": page,
        "page_size": page_size,
        "total_pages": ceil(total / page_size) if page_size else 0,
    }
