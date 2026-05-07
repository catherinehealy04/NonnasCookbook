"""NFR-U1-SEC-02: CORS rejects unlisted origins.
NFR-U1-SEC-03: All 4 security headers present on every response.
"""
import pytest
from fastapi.testclient import TestClient

from backend_api.main import app

REQUIRED_SECURITY_HEADERS = {
    "x-content-type-options": "nosniff",
    "x-frame-options": "DENY",
    "referrer-policy": "strict-origin-when-cross-origin",
    "cache-control": "no-store",
}


def test_security_headers_present(client):
    resp = client.get("/health/live")
    for header, value in REQUIRED_SECURITY_HEADERS.items():
        assert header in resp.headers, f"Missing header: {header}"
        assert resp.headers[header] == value


def test_security_headers_on_error_response(client):
    resp = client.get("/api/nonexistent-xyz")
    for header in REQUIRED_SECURITY_HEADERS:
        assert header in resp.headers


def test_cors_rejects_unlisted_origin():
    """Requests from an unlisted origin must not receive Access-Control-Allow-Origin."""
    with TestClient(app, raise_server_exceptions=False) as c:
        resp = c.options(
            "/api/recipes",
            headers={
                "Origin": "http://malicious.example.com",
                "Access-Control-Request-Method": "GET",
            },
        )
    assert "access-control-allow-origin" not in resp.headers


def test_request_id_echoed(client):
    resp = client.get("/health/live", headers={"X-Request-ID": "test-id-123"})
    assert resp.headers.get("x-request-id") == "test-id-123"


def test_request_id_generated_if_absent(client):
    resp = client.get("/health/live")
    assert "x-request-id" in resp.headers
    assert len(resp.headers["x-request-id"]) == 36  # UUID format
