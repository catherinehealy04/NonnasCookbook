"""NFR-U1-REL-02: health endpoint tests against real DB + Redis."""
import pytest


async def test_ready_returns_200_when_healthy(client):
    resp = await client.get("/health/ready")
    assert resp.status_code == 200
    body = resp.json()
    assert body["status"] == "ready"
    assert body["db"] == "ok"
    assert body["redis"] == "ok"


async def test_live_always_200(client):
    resp = await client.get("/health/live")
    assert resp.status_code == 200
    assert resp.json()["status"] == "alive"
