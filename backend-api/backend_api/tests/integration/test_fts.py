"""PBT-U1-09: FTS trigger coverage — search_vector contains ingredient/instruction terms."""
from datetime import datetime, timezone
from uuid import uuid4

import pytest
from hypothesis import given, settings
from hypothesis import strategies as st
from sqlalchemy import select, text

from backend_api.db.models import RecipeOrm, UserOrm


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


async def _insert_recipe_with_ingredients(session, user_id, ingredients, instructions=None):
    now = datetime.now(tz=timezone.utc)
    recipe = RecipeOrm(
        processing_status="APPROVED",
        is_nonna_recipe=False,
        title="FTS Test Recipe",
        ingredients=ingredients,
        instructions=instructions or ["Mix and cook"],
        cuisine=[], course=[], dietary=[], season=[],
        created_by_user_id=user_id,
        created_at=now, updated_at=now,
    )
    session.add(recipe)
    await session.commit()
    return recipe.recipe_id


async def test_fts_contains_ingredient_name(session):
    """PBT-U1-09: after INSERT, search_vector contains the ingredient name."""
    user = await _create_user(session)
    recipe_id = await _insert_recipe_with_ingredients(
        session, user.user_id,
        ingredients=[{"name": "saffron", "raw": "a pinch of saffron", "quantity": None, "unit": None}],
    )
    result = await session.execute(
        text("SELECT search_vector @@ plainto_tsquery('english', 'saffron') FROM recipes WHERE recipe_id = :id"),
        {"id": recipe_id},
    )
    assert result.scalar() is True, "search_vector must contain 'saffron'"


async def test_fts_contains_instruction_term(session):
    """PBT-U1-09: search_vector covers instruction text (weight D)."""
    user = await _create_user(session)
    recipe_id = await _insert_recipe_with_ingredients(
        session, user.user_id,
        ingredients=[{"name": "flour", "raw": "flour", "quantity": 200.0, "unit": "g"}],
        instructions=["Combine and bake in preheated oven"],
    )
    result = await session.execute(
        text("SELECT search_vector @@ plainto_tsquery('english', 'bake') FROM recipes WHERE recipe_id = :id"),
        {"id": recipe_id},
    )
    assert result.scalar() is True, "search_vector must contain 'bake' from instructions"


async def test_fts_null_quantity_and_unit_handled(session):
    """PBT-U1-09: ingredient with null quantity/unit does not break trigger."""
    user = await _create_user(session)
    recipe_id = await _insert_recipe_with_ingredients(
        session, user.user_id,
        ingredients=[
            {"name": "basil", "raw": "fresh basil leaves", "quantity": None, "unit": None},
            {"name": "olive oil", "raw": "drizzle of olive oil", "quantity": None, "unit": None},
        ],
    )
    result = await session.execute(
        text("SELECT search_vector IS NOT NULL FROM recipes WHERE recipe_id = :id"),
        {"id": recipe_id},
    )
    assert result.scalar() is True


async def test_fts_gin_index_used(session):
    """NFR-U1-PERF-02: FTS query uses GIN index, not seq scan."""
    result = await session.execute(
        text("""
            EXPLAIN (FORMAT JSON)
            SELECT recipe_id FROM recipes
            WHERE search_vector @@ plainto_tsquery('english', 'pasta')
            LIMIT 20
        """)
    )
    plan_json = result.scalar()
    plan_str = str(plan_json)
    assert "Seq Scan" not in plan_str or "Bitmap Index Scan" in plan_str or "Index Scan" in plan_str
