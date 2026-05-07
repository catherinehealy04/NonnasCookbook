"""PBT-U1-06: RecipePatchRequest partial update semantics.
PBT-U1-07: pre-approval gate rejects missing title/ingredients/instructions.
"""
from datetime import datetime, timezone
from uuid import uuid4

import pytest
from sqlalchemy import select

from backend_api.db.models import RecipeOrm, UserOrm
from backend_api.services.review_service import approve_recipe, patch_recipe


async def _create_user(session):
    now = datetime.now(tz=timezone.utc)
    user = UserOrm(
        email=f"{uuid4()}@test.com", username=str(uuid4())[:20],
        password_hash="hash", role="ADMIN",
        created_at=now, updated_at=now,
    )
    session.add(user)
    await session.flush()
    return user


async def _create_awaiting_review_recipe(session, user_id, title="Test", ingredients=None, instructions=None):
    now = datetime.now(tz=timezone.utc)
    recipe = RecipeOrm(
        processing_status="AWAITING_REVIEW",
        review_status="UNREVIEWED",
        is_nonna_recipe=False,
        title=title,
        ingredients=ingredients or [],
        instructions=instructions or [],
        cuisine=[], course=[], dietary=[], season=[],
        created_by_user_id=user_id,
        created_at=now, updated_at=now,
    )
    session.add(recipe)
    await session.flush()
    return recipe


async def test_partial_patch_only_updates_specified_fields(session):
    """PBT-U1-06: only non-None fields in patch_data are applied."""
    user = await _create_user(session)
    original_title = "Original Title"
    recipe = await _create_awaiting_review_recipe(session, user.user_id, title=original_title)
    original_description = "original description"
    recipe.description = original_description
    await session.commit()

    await patch_recipe(
        recipe_id=recipe.recipe_id,
        admin_user_id=user.user_id,
        patch_data={"title": "Updated Title"},
        session=session,
    )

    result = await session.execute(select(RecipeOrm).where(RecipeOrm.recipe_id == recipe.recipe_id))
    updated = result.scalar_one()
    assert updated.title == "Updated Title"
    assert updated.description == original_description, "description should be unchanged"


async def test_approve_rejects_missing_title(session):
    """PBT-U1-07: approval gate rejects recipe with no title."""
    from fastapi import HTTPException
    user = await _create_user(session)
    recipe = await _create_awaiting_review_recipe(
        session, user.user_id, title="", instructions=[{"step": "cook"}],
        ingredients=[{"name": "flour", "raw": "flour", "quantity": None, "unit": None}]
    )
    await session.commit()
    with pytest.raises(HTTPException) as exc_info:
        await approve_recipe(recipe.recipe_id, user.user_id, session)
    assert exc_info.value.status_code == 409


async def test_approve_rejects_empty_ingredients(session):
    """PBT-U1-07: approval gate rejects recipe with no ingredients."""
    from fastapi import HTTPException
    user = await _create_user(session)
    recipe = await _create_awaiting_review_recipe(
        session, user.user_id, title="Good Title",
        instructions=[{"step": "cook"}], ingredients=[]
    )
    await session.commit()
    with pytest.raises(HTTPException) as exc_info:
        await approve_recipe(recipe.recipe_id, user.user_id, session)
    assert exc_info.value.status_code == 409


async def test_approve_rejects_empty_instructions(session):
    """PBT-U1-07: approval gate rejects recipe with no instructions."""
    from fastapi import HTTPException
    user = await _create_user(session)
    recipe = await _create_awaiting_review_recipe(
        session, user.user_id, title="Good Title",
        ingredients=[{"name": "flour", "raw": "flour", "quantity": None, "unit": None}],
        instructions=[]
    )
    await session.commit()
    with pytest.raises(HTTPException) as exc_info:
        await approve_recipe(recipe.recipe_id, user.user_id, session)
    assert exc_info.value.status_code == 409
