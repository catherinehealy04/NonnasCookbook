"""Fast CI conftest — no real DB or Redis required."""
from unittest.mock import AsyncMock, MagicMock

import pytest
from fastapi.testclient import TestClient
from httpx import ASGITransport, AsyncClient

from backend_api.db.session import get_session
from backend_api.main import app
from backend_api.services.auth_service import get_current_user


@pytest.fixture
def mock_session():
    return AsyncMock()


@pytest.fixture
def mock_admin_user():
    user = MagicMock()
    user.user_id = __import__("uuid").uuid4()
    user.role = "ADMIN"
    user.email = "admin@test.com"
    user.username = "admin"
    return user


@pytest.fixture
def mock_viewer_user():
    user = MagicMock()
    user.user_id = __import__("uuid").uuid4()
    user.role = "VIEWER"
    user.email = "viewer@test.com"
    user.username = "viewer"
    return user


@pytest.fixture
def client(mock_session, mock_viewer_user):
    app.dependency_overrides[get_session] = lambda: mock_session
    app.dependency_overrides[get_current_user] = lambda: mock_viewer_user
    with TestClient(app, raise_server_exceptions=False) as c:
        yield c
    app.dependency_overrides.clear()


@pytest.fixture
async def async_client(mock_session, mock_viewer_user):
    app.dependency_overrides[get_session] = lambda: mock_session
    app.dependency_overrides[get_current_user] = lambda: mock_viewer_user
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as ac:
        yield ac
    app.dependency_overrides.clear()
