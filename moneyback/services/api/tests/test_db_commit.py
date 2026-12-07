"""The request's transaction commits before the response is sent (deps/db.py)."""

from __future__ import annotations

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

PREFS = {"email_new_matches": False, "email_deadlines": False, "email_marketing": False, "sms_enabled": False}


def test_commit_failure_is_not_reported_as_success(client, make_user, monkeypatch):
    user = make_user()
    quiet = TestClient(client.app, raise_server_exceptions=False)

    def boom(self: Session) -> None:
        raise RuntimeError("commit failed")

    monkeypatch.setattr(Session, "commit", boom)
    r = quiet.put("/v1/me/notification-prefs", headers=user.h(), json=PREFS)
    monkeypatch.undo()
    assert r.status_code == 500


def test_write_is_visible_to_the_next_request(make_user):
    user = make_user()
    assert user.put("/v1/me/notification-prefs", json=PREFS).status_code == 200
    assert user.get("/v1/me/notification-prefs").json() == PREFS
