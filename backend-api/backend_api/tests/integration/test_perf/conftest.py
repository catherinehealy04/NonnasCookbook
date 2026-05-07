"""Performance test fixtures: 500-recipe seed database."""
from datetime import datetime, timezone
from uuid import uuid4

import pytest

from backend_api.db.models import RecipeOrm, UserOrm


@pytest.fixture(scope="session")
async def seeded_user(session_factory):
    async with session_factory() as session:
        now = datetime.now(tz=timezone.utc)
        user = UserOrm(
            email=f"perf-{uuid4()}@test.com",
            username=f"perf-{str(uuid4())[:8]}",
            password_hash="hash",
            role="VIEWER",
            created_at=now,
            updated_at=now,
        )
        session.add(user)
        await session.commit()
        return user.user_id


@pytest.fixture(scope="session")
async def seeded_500_recipes(session_factory, seeded_user):
    """Insert 500 APPROVED recipes for latency benchmarks."""
    async with session_factory() as session:
        now = datetime.now(tz=timezone.utc)
        recipes = []
        for i in range(500):
            recipe = RecipeOrm(
                processing_status="APPROVED",
                is_nonna_recipe=(i % 10 == 0),
                title=f"Recipe {i}: Pasta with {['tomato', 'basil', 'garlic', 'olive oil', 'cheese'][i % 5]}",
                description=f"A traditional Italian recipe number {i}",
                ingredients=[
                    {"name": "pasta", "raw": "200g pasta", "quantity": 200.0, "unit": "g"},
                    {"name": ["tomato", "basil", "garlic"][i % 3], "raw": "to taste", "quantity": None, "unit": None},
                ],
                instructions=["Boil pasta", "Add sauce", "Serve hot"],
                cuisine=[{"dimension": "cuisine", "value": "italian", "registry_version": "1.0"}],
                course=[{"dimension": "course", "value": "main", "registry_version": "1.0"}],
                dietary=[],
                season=[],
                overall_confidence=0.85,
                created_by_user_id=seeded_user,
                created_at=now,
                updated_at=now,
            )
            recipes.append(recipe)
        session.add_all(recipes)
        await session.commit()
        return seeded_user
