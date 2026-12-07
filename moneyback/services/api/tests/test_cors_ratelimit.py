"""Regression: CORS preflights are never rate-limited, and rate-limit responses carry CORS headers."""

from __future__ import annotations

import pytest
from fastapi.testclient import TestClient
from mb_core.config import get_settings

ORIGIN = "http://localhost:3000"


@pytest.fixture
def local_app(monkeypatch):
    monkeypatch.setenv("ENV", "local")  # rate limiting is skipped in ENV=test
    get_settings.cache_clear()
    from mb_api.main import create_app

    try:
        yield TestClient(create_app())
    finally:
        monkeypatch.setenv("ENV", "test")
        get_settings.cache_clear()


def test_preflight_is_not_rate_limited(local_app):
    for _ in range(80):  # anonymous bucket allows 60/min
        r = local_app.options(
            "/v1/me/export",
            headers={"Origin": ORIGIN, "Access-Control-Request-Method": "POST"},
        )
        assert r.status_code == 200
        assert r.headers["access-control-allow-origin"] == ORIGIN


def test_429_carries_cors_headers(local_app):
    statuses = [local_app.get("/v1/other-places", headers={"Origin": ORIGIN}).status_code for _ in range(62)]
    assert 429 in statuses
    r = local_app.get("/v1/other-places", headers={"Origin": ORIGIN})
    assert r.status_code == 429
    assert r.headers["access-control-allow-origin"] == ORIGIN
    assert r.headers["content-type"].startswith("application/problem+json")
