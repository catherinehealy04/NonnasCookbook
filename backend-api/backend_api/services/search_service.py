from math import ceil
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from backend_api.db.models import RecipeOrm
from backend_api.db.query_builder import RecipeQueryBuilder


async def browse_recipes(
    current_user_id: UUID,
    session: AsyncSession,
    cuisine: list[str] | None = None,
    dietary: list[str] | None = None,
    course: list[str] | None = None,
    season: list[str] | None = None,
    nonna_only: bool = False,
    page: int = 1,
    page_size: int = 20,
) -> dict:
    """Browse APPROVED recipes with optional filters. Returns paginated result."""
    builder = (
        RecipeQueryBuilder()
        .base(current_user_id)
        .apply_filters(cuisine=cuisine, dietary=dietary, course=course, season=season, nonna_only=nonna_only)
    )
    total = await _count(session, builder)
    rows = await session.execute(
        builder.apply_pagination(page, page_size).build()
    )
    items = rows.all()
    return _paginated(items, total, page, page_size)


async def search_recipes(
    q: str,
    current_user_id: UUID,
    session: AsyncSession,
    cuisine: list[str] | None = None,
    dietary: list[str] | None = None,
    course: list[str] | None = None,
    season: list[str] | None = None,
    nonna_only: bool = False,
    page: int = 1,
    page_size: int = 20,
) -> dict:
    """FTS search via search_vector column (DP-U1-FTS-01)."""
    builder = (
        RecipeQueryBuilder()
        .base(current_user_id)
        .apply_filters(cuisine=cuisine, dietary=dietary, course=course, season=season, nonna_only=nonna_only)
        .apply_fts(q)
    )
    total = await _count(session, builder)
    rows = await session.execute(
        builder.apply_pagination(page, page_size).build()
    )
    items = rows.all()
    return _paginated(items, total, page, page_size)


async def _count(session: AsyncSession, builder: RecipeQueryBuilder) -> int:
    count_stmt = select(func.count()).select_from(
        builder.build().subquery()
    )
    result = await session.execute(count_stmt)
    return result.scalar_one()


def _paginated(items: list, total: int, page: int, page_size: int) -> dict:
    return {
        "items": items,
        "total_count": total,
        "page": page,
        "page_size": page_size,
        "total_pages": ceil(total / page_size) if page_size else 0,
    }
