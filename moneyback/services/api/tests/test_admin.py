import io

from helpers import setup_profile

SETTLEMENT = {
    "slug": "admin-test-settlement",
    "title": "Example Admin Settlement",
    "defendant": "Example Co",
    "official_url": "https://example.com/s",
    "claim_url": "https://example.com/s/claim",
    "claim_deadline": "2030-01-01T23:59:00-05:00",
    "deadline_tz": "America/New_York",
    "proof_required": "none",
    "criteria": {
        "logic": "all",
        "criteria": [
            {
                "id": "q1",
                "type": "owned_product",
                "question": "Did you own an Example widget?",
                "required": True,
            }
        ],
    },
}


def test_admin_requires_role_and_mfa(make_user):
    assert make_user().get("/v1/admin/sources").status_code == 403
    assert make_user(role="ops", mfa=False).get("/v1/admin/sources").status_code == 403
    ops = make_user(role="ops", mfa=True)
    assert ops.get("/v1/admin/sources").status_code == 200
    assert ops.get("/v1/admin/flags").status_code == 403  # admin only


def test_cannot_activate_unapproved_source(make_user):
    ops = make_user(role="ops", mfa=True)
    r = ops.patch("/v1/admin/sources/US_MISSINGMONEY", {"status": "active"})
    assert r.status_code == 409


def test_settlement_publish_and_four_eyes(make_user):
    ops = make_user(role="ops", mfa=True)
    banned = dict(SETTLEMENT, slug="banned-copy", title="Free money guaranteed")
    assert ops.post("/v1/admin/settlements", banned).status_code == 422
    s = ops.post("/v1/admin/settlements", SETTLEMENT).json()
    assert s["status"] == "draft"
    user = make_user()
    assert user.get(f"/v1/settlements/{SETTLEMENT['slug']}").status_code == 404  # drafts never visible
    # Simulate an LLM draft created by this ops user → same person may not publish
    import uuid

    from mb_core.db.models import Settlement
    from mb_core.db.session import session_scope

    with session_scope() as db:
        db.get(Settlement, uuid.UUID(s["id"])).extracted_by = "llm"
    assert ops.post(f"/v1/admin/settlements/{s['id']}/publish").status_code == 403
    reviewer = make_user(role="ops", mfa=True)
    pub = reviewer.post(f"/v1/admin/settlements/{s['id']}/publish").json()
    assert pub["status"] == "published" and pub["reviewed_by"] == reviewer.user_id
    assert user.get(f"/v1/settlements/{SETTLEMENT['slug']}").status_code == 200
    # editing criteria bumps version and returns to review
    edited = dict(
        SETTLEMENT,
        criteria={
            "logic": "all",
            "criteria": [
                {
                    "id": "q2",
                    "type": "used_service",
                    "question": "Did you use the Example service?",
                    "required": True,
                }
            ],
        },
    )
    up = reviewer.put(f"/v1/admin/settlements/{s['id']}", edited).json()
    assert up["criteria_version"] == 2 and up["status"] == "in_review"
    assert (
        reviewer.post(f"/v1/admin/settlements/{s['id']}/withdraw", {"reason": "test withdraw"}).json()[
            "status"
        ]
        == "withdrawn"
    )


def test_publish_requires_complete_fields(make_user):
    ops = make_user(role="ops", mfa=True)
    s = ops.post("/v1/admin/settlements", dict(SETTLEMENT, slug="incomplete-one", claim_url=None)).json()
    r = ops.post(f"/v1/admin/settlements/{s['id']}/publish")
    assert r.status_code == 422 and "claim_url" in r.json()["detail"]


def test_success_fee_guards(make_user):
    ops = make_user(role="ops", mfa=True)
    admin = make_user(role="admin", mfa=True)
    body = {"name": "Testland", "success_fee_allowed": True}
    assert ops.put("/v1/admin/state-rules/ZT", body).status_code == 403
    assert admin.put("/v1/admin/state-rules/ZT", body).status_code == 422  # needs legal_review_ref
    assert admin.put("/v1/admin/flags/success_fee", {"enabled": True}).status_code == 409
    flags = {f["key"]: f["enabled"] for f in admin.get("/v1/admin/flags").json()}
    assert flags["success_fee"] is False


def test_support_lookup_masked_and_audited(make_user):
    target = make_user(email="lookup-target@example.com")
    setup_profile(target)
    sup = make_user(role="support", mfa=True)
    found = sup.get("/v1/admin/support/users?email=lookup-target@example.com").json()
    assert found[0]["email"].startswith("l***@")
    view = sup.get(f"/v1/admin/support/users/{target.user_id}").json()
    assert view["names"][0]["last"] != "Quillfeather"
    revealed = sup.get(f"/v1/admin/support/users/{target.user_id}?reveal=true").json()
    assert revealed["names"][0]["last"] == "Quillfeather"
    from mb_core.db.models import AuditLog
    from mb_core.db.session import session_scope
    from sqlalchemy import select

    with session_scope() as s:
        actions = set(s.scalars(select(AuditLog.action).where(AuditLog.target_id == target.user_id)))
    assert {"admin.view_user", "admin.reveal_user"} <= actions


def test_audit_log_is_append_only():
    import pytest
    from mb_core.db.session import get_engine
    from sqlalchemy import text
    from sqlalchemy.exc import DBAPIError

    with get_engine().begin() as c:
        c.execute(text("INSERT INTO audit_log (action) VALUES ('test.append')"))
    with pytest.raises(DBAPIError):
        with get_engine().begin() as c:
            c.execute(text("UPDATE audit_log SET action = 'x' WHERE action = 'test.append'"))


def test_manual_upload_and_runs(make_user, records):
    ops = make_user(role="ops", mfa=True)
    csv = b"PROPERTY_ID,OWNER_NAME\n1,X\n"  # schema drift → failed
    r = ops.c.post(
        "/v1/admin/sources/TX_CPA/upload",
        headers=ops.h(),
        files={"file": ("tx.csv", io.BytesIO(csv), "text/csv")},
    )
    assert r.status_code == 202
    runs = ops.get("/v1/admin/runs?source=TX_CPA").json()
    assert runs[0]["status"] == "failed" and runs[0]["validation_report"]["checks"]["schema_drift"]
    assert (
        ops.c.post(
            "/v1/admin/sources/US_MISSINGMONEY/upload",
            headers=ops.h(),
            files={"file": ("x.csv", io.BytesIO(b"a"), "text/csv")},
        ).status_code
        == 409
    )
    q = ops.get("/v1/admin/match-quality").json()
    assert "by_tier_state" in q


def test_verify_former_name(make_user):
    u = make_user()
    u.post("/v1/me/profile/names", {"kind": "legal", "first_name": "A", "last_name": "B"})
    nid = u.post("/v1/me/profile/names", {"kind": "former", "first_name": "A", "last_name": "C"}).json()["id"]
    sup = make_user(role="support", mfa=True)
    assert (
        sup.post(
            f"/v1/admin/support/names/{nid}/verify-former", {"reason": "marriage certificate reviewed"}
        ).status_code
        == 200
    )
    assert u.get("/v1/me/profile").json()["names"][1]["former_verified"] is True


def test_naive_deadline_is_read_in_its_timezone(make_user):
    """Review finding: a deadline typed without an offset used to be stored as UTC."""
    ops = make_user(role="ops", mfa=True)
    body = dict(SETTLEMENT, slug="tz-naive-settlement", claim_deadline="2030-12-31T23:59:00")
    s = ops.post("/v1/admin/settlements", dict(body, deadline_tz="America/Los_Angeles")).json()
    from datetime import datetime

    assert datetime.fromisoformat(s["claim_deadline"]).utcoffset() is not None
    from datetime import UTC

    utc = datetime.fromisoformat(s["claim_deadline"]).astimezone(UTC)
    assert utc.isoformat().startswith("2031-01-01T07:59")  # 23:59 Pacific
    bad = dict(body, slug="tz-bad-settlement", deadline_tz="Mars/Olympus")
    assert ops.post("/v1/admin/settlements", bad).status_code == 422
    no_tz = dict(body, slug="tz-none-settlement", deadline_tz=None)
    assert ops.post("/v1/admin/settlements", no_tz).status_code == 422
