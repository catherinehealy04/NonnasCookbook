"""PBT-U1-03: soft-deleted recipes excluded from browse/search.
PBT-U1-04: is_favourited LEFT JOIN correctness.
"""
from datetime import datetime, timezone
from uuid import uuid4

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from sqlalchemy import insert

from backend_api.db.models import FavouriteOrm, RecipeOrm, UserOrm


async def _create_approved_recipe(session, user_id, title="Test"):
    now = datetime.now(tz=timezone.utc)
    recipe = RecipeOrm(
        processing_status="APPROVED",
        is_nonna_recipe=False,
        title=title,
        ingredients=[],
        instructions=[{"step": "test"}],
        cuisine=[], course=[], dietary=[], season=[],
        created_by_user_id=user_id,
        created_at=now, updated_at=now,
    )
    session.add(recipe)
    await session.flush()
    return recipe


async def _create_user(session):
    now = datetime.now(tz=timezone.utc)
    user = UserOrm(
        email=f"{uuid4()}@test.com", username=str(uuid4())[:20],
        password_hash="hash", role="VIEWER",
        created_at=now, updated_at=now,
    )
    session.add(user)
    await session.flush()
    return user


async def test_soft_deleted_recipe_excluded_from_browse(session, client):
    """PBT-U1-03: soft-deleted recipes must not appear in browse results."""
    from backend_api.db.session import get_session
    from backend_api.main import app
    from backend_api.services.auth_service import get_current_user

    user = await _create_user(session)
    recipe = await _create_approved_recipe(session, user.user_id, title="Secret Recipe")
    await session.commit()

    # Soft-delete it
    from datetime import datetime, timezone
    from sqlalchemy import update
    await session.execute(
        update(RecipeOrm)
        .where(RecipeOrm.recipe_id == recipe.recipe_id)
        .values(deleted_at=datetime.now(tz=timezone.utc))
    )
    await session.commit()

    from backend_api.db.query_builder import RecipeQueryBuilder
    builder = RecipeQueryBuilder().base(user.user_id)
    result = await session.execute(builder.build())
    rows = result.all()
    recipe_ids = [row[0].recipe_id for row in rows]
    assert recipe.recipe_id not in recipe_ids, "Soft-deleted recipe must not appear in browse"


async def test_is_favourited_true_for_favourited_recipe(session):
    """PBT-U1-04: is_favourited = True for a recipe the user has favourited."""
    now = datetime.now(tz=timezone.utc)
    user = await _create_user(session)
    recipe = await _create_approved_recipe(session, user.user_id)

    fav = FavouriteOrm(user_id=user.user_id, recipe_id=recipe.recipe_id, created_at=now)
    session.add(fav)
    await session.commit()

    from backend_api.db.query_builder import RecipeQueryBuilder
    result = await session.execute(
        RecipeQueryBuilder().base(user.user_id).build()
    )
    rows = result.all()
    target = next((r for r in rows if r[0].recipe_id == recipe.recipe_id), None)
    assert target is not None
    assert target[1] is True, "is_favourited should be True for favourited recipe"


async def test_is_favourited_false_for_unfavourited_recipe(session):
    """PBT-U1-04: is_favourited = False for a recipe the user has NOT favourited."""
    user = await _create_user(session)
    recipe = await _create_approved_recipe(session, user.user_id)
    await session.commit()

    from backend_api.db.query_builder import RecipeQueryBuilder
    result = await session.execute(
        RecipeQueryBuilder().base(user.user_id).build()
    )
    rows = result.all()
    target = next((r for r in rows if r[0].recipe_id == recipe.recipe_id), None)
    assert target is not None
    assert target[1] is False, "is_favourited should be False for non-favourited recipe"
