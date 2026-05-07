from uuid import UUID

from sqlalchemy import Select, and_, case, func, or_, select
from sqlalchemy.orm import aliased

from backend_api.db.models import FavouriteOrm, RecipeOrm


class RecipeQueryBuilder:
    """Composable query builder for recipe list endpoints (DP-U1-QUERY-01)."""

    def __init__(self) -> None:
        self._stmt: Select | None = None
        self._fav_alias = aliased(FavouriteOrm)

    def base(self, current_user_id: UUID) -> "RecipeQueryBuilder":
        """
        Base approved, non-deleted query with LEFT JOIN favourites for is_favourited.
        All list queries start here.
        """
        fav = self._fav_alias
        self._stmt = (
            select(
                RecipeOrm,
                case(
                    (fav.favourite_id.isnot(None), True),
                    else_=False,
                ).label("is_favourited"),
            )
            .outerjoin(
                fav,
                and_(
                    fav.recipe_id == RecipeOrm.recipe_id,
                    fav.user_id == current_user_id,
                ),
            )
            .where(
                RecipeOrm.processing_status == "APPROVED",
                RecipeOrm.deleted_at.is_(None),
            )
            .order_by(RecipeOrm.created_at.desc())
        )
        return self

    def apply_filters(
        self,
        cuisine: list[str] | None = None,
        dietary: list[str] | None = None,
        course: list[str] | None = None,
        season: list[str] | None = None,
        nonna_only: bool = False,
    ) -> "RecipeQueryBuilder":
        """
        Apply dimension filters. Multiple values within a dimension are OR-ed;
        dimensions are AND-ed with each other.

        Labels are stored as JSONB arrays of objects: [{"value": "italian", ...}].
        contains([{"value": v}]) generates: column @> '[{"value": "v"}]'::jsonb
        which correctly checks if the array contains an element matching the value.
        """
        assert self._stmt is not None, "Call base() before apply_filters()"
        for dim, values in [
            ("cuisine", cuisine),
            ("dietary", dietary),
            ("course", course),
            ("season", season),
        ]:
            if values:
                col = RecipeOrm.__table__.c[dim]
                self._stmt = self._stmt.where(
                    or_(*[col.contains([{"value": v}]) for v in values])
                )
        if nonna_only:
            self._stmt = self._stmt.where(RecipeOrm.is_nonna_recipe == True)  # noqa: E712
        return self

    def apply_fts(self, q: str) -> "RecipeQueryBuilder":
        """
        Apply full-text search using the trigger-maintained search_vector column (DP-U1-FTS-01).
        Replaces default created_at ordering with ts_rank_cd relevance ordering.
        """
        assert self._stmt is not None, "Call base() before apply_fts()"
        tsq = func.plainto_tsquery("english", q)
        self._stmt = (
            self._stmt
            .where(RecipeOrm.search_vector.op("@@")(tsq))
            .order_by(func.ts_rank_cd(RecipeOrm.search_vector, tsq).desc())
        )
        return self

    def apply_pagination(self, page: int, page_size: int) -> "RecipeQueryBuilder":
        """Apply LIMIT / OFFSET. page is 1-indexed."""
        assert self._stmt is not None, "Call base() before apply_pagination()"
        offset = (page - 1) * page_size
        self._stmt = self._stmt.limit(page_size).offset(offset)
        return self

    def build(self) -> Select:
        assert self._stmt is not None, "Call base() before build()"
        return self._stmt
