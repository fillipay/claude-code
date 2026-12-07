"""Regressions from the security review: deleted-account sessions, idempotency scoping, rate limits."""

from __future__ import annotations

import time

import jwt
import pytest
from fastapi.testclient import TestClient
from helpers import setup_profile
from mb_core.config import get_settings


def _reissue(api, ttl=7200, iat=None):
    """A different token for the same subject (as after a Clerk session refresh)."""
    claims = jwt.decode(api.token, options={"verify_signature": False})
    now = int(time.time()) if iat is None else iat
    claims |= {"iat": now, "exp": now + ttl}
    return jwt.encode(claims, get_settings().dev_jwt_secret, algorithm="HS256")


def test_pre_deletion_token_cannot_recreate_the_account(make_user, client):
    api = make_user()
    old = _reissue(api, iat=int(time.time()) - 5)
    assert api.post("/v1/me/delete").status_code == 202  # purge runs eagerly in tests
    r = client.get("/v1/me", headers={"Authorization": f"Bearer {old}"})
    assert r.status_code == 401


def test_free_claim_survives_delete_and_resignup(make_user, client):
    api = make_user()
    import uuid

    from mb_core.db.models import User
    from mb_core.db.session import session_scope

    with session_scope() as s:
        s.get(User, uuid.UUID(api.user_id)).free_full_claim_used = True
    email = jwt.decode(api.token, options={"verify_signature": False})["email"]
    assert api.post("/v1/me/delete").status_code == 202
    time.sleep(1.1)  # iat has whole-second precision
    again = make_user(email=email)
    me = again.get("/v1/me").json()
    assert me["free_full_claim_used"] is True and me["profile_complete"] is False


def test_idempotency_replays_across_token_refresh(make_user):
    api = make_user()
    setup_profile(api)
    h = api.idem()
    first = api.c.post("/v1/claims", headers=h, json={"kind": "settlement", "settlement_slug": "nope"})
    assert first.status_code == 404  # errors are not cached
    h2 = api.idem()
    r1 = api.c.post("/v1/me/export", headers=h2)
    refreshed = dict(h2, Authorization=f"Bearer {_reissue(api)}")
    r2 = api.c.post("/v1/me/export", headers=refreshed)
    assert r1.status_code == 202 and r2.status_code == 202
    assert r2.headers.get("Idempotent-Replayed") == "true" and r1.json()["id"] == r2.json()["id"]


def test_idempotency_key_is_scoped_to_the_user(make_user):
    a, b = make_user(), make_user()
    setup_profile(a)
    setup_profile(b)
    key = {"Idempotency-Key": "shared-key"}
    ra = a.c.post("/v1/me/export", headers=a.h(**key))
    rb = b.c.post("/v1/me/export", headers=b.h(**key))
    assert ra.json()["id"] != rb.json()["id"] and "Idempotent-Replayed" not in rb.headers


def test_replay_is_refused_once_deletion_is_requested(make_user):
    api = make_user()
    h = api.idem()
    assert api.c.post("/v1/me/export", headers=h).status_code == 202
    import uuid

    from mb_core.db.models import User
    from mb_core.db.session import session_scope
    from sqlalchemy import func

    with session_scope() as s:
        s.get(User, uuid.UUID(api.user_id)).deleted_requested_at = func.now()
    r = api.c.post("/v1/me/export", headers=h)
    assert r.status_code == 403 and "Idempotent-Replayed" not in r.headers


def test_concurrent_duplicate_gets_409(make_user):
    import redis
    from mb_core.crypto import keyed_hash

    api = make_user()
    h = api.idem()
    sub = jwt.decode(api.token, options={"verify_signature": False})["sub"]
    rkey = "idem:" + keyed_hash(get_settings().hmac_key, f"{sub}|/v1/me/export|{h['Idempotency-Key']}")
    redis.Redis.from_url(get_settings().redis_url).set(rkey + ":lock", "1", ex=30)  # first one in flight
    assert api.c.post("/v1/me/export", headers=h).status_code == 409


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


def test_forged_tokens_share_the_anonymous_bucket(local_app):
    codes = [
        local_app.get("/v1/other-places", headers={"Authorization": f"Bearer forged{i}"}).status_code
        for i in range(62)
    ]
    assert 429 in codes
