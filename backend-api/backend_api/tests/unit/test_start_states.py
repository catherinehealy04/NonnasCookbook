"""PBT-U1-08: /start endpoint state response table tests."""
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import pytest
from httpx import ASGITransport, AsyncClient

from backend_api.main import app
from backend_api.db.session import get_session
from backend_api.services.auth_service import require_internal_token


def _session_with_status(status: str):
    session = AsyncMock()
    row = MagicMock()
    row.processing_status = status
    session.execute.return_value.one_or_none.return_value = row
    return session


@pytest.fixture(autouse=True)
def override_internal_token():
    app.dependency_overrides[require_internal_token] = lambda: None
    yield
    app.dependency_overrides.clear()


@pytest.mark.parametrize("status,expected_http", [
    ("PENDING", 200),
    ("IN_PROGRESS", 200),
    ("AWAITING_REVIEW", 422),
    ("APPROVED", 422),
    ("REJECTED", 422),
    ("FAILED", 422),
])
async def test_recipe_start_state_table(status, expected_http):
    recipe_id = uuid4()
    session = _session_with_status(status)
    app.dependency_overrides[get_session] = lambda: session
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as client:
        resp = await client.post(
            f"/internal/recipes/{recipe_id}/start",
            headers={"X-Internal-Token": "test"},
        )
    assert resp.status_code == expected_http, f"status={status}: expected {expected_http}, got {resp.status_code}"
    app.dependency_overrides.pop(get_session, None)
