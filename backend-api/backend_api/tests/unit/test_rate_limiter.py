"""NFR-U1-SEC-04: slowapi IP-keyed rate limiting on POST /api/auth/login.
Rate limiter counts ALL requests (not just failures) from the same IP.
"""
from unittest.mock import AsyncMock, MagicMock, patch

import pytest
from fastapi.testclient import TestClient

from backend_api.main import app


def _login_body():
    return {"email": "test@example.com", "password": "wrongpassword"}


@pytest.mark.slow
def test_rate_limit_triggered_after_5_requests():
    """
    5 requests from the same IP are allowed (may return 401 for wrong credentials).
    6th request from the same IP within the window returns 429.
    Note: TestClient uses a fixed IP (testclient) for all requests.
    """
    with patch("backend_api.routers.auth.verify_password", return_value=False):
        with TestClient(app, raise_server_exceptions=False) as client:
            responses = []
            for _ in range(5):
                r = client.post("/api/auth/login", json=_login_body())
                responses.append(r.status_code)
            # All 5 should be 401 (wrong password), not 429
            assert all(s == 401 for s in responses), f"Expected all 401, got {responses}"
            # 6th should be 429
            r6 = client.post("/api/auth/login", json=_login_body())
            assert r6.status_code == 429, f"Expected 429, got {r6.status_code}"
            assert "retry-after" in r6.headers
