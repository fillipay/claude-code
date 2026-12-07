import pytest
from helpers import scan, setup_profile, subscribe, verify


@pytest.fixture
def unlocked(make_user, records):
    api = make_user()
    setup_profile(api)
    scan(api)
    verify(api)
    subscribe(api)
    mid = api.get("/v1/matches?tier=likely").json()["items"][0]["id"]
    return api, mid


def test_property_claim_flow(unlocked):
    api, mid = unlocked
    r = api.post("/v1/claims", {"kind": "property", "match_id": mid}, idem=True)
    assert r.status_code == 201, r.text
    c = r.json()
    assert c["status"] == "started" and c["official_url"] and c["disclosure_text"]
    assert any(f["label"] == "Property ID" for f in c["copy_fields"])
    # checklist completes → system moves to ready
    for item in [x["item"] for x in c["checklist"]]:
        c = api.post(f"/v1/claims/{c['id']}/checklist", {"item": item, "done": True}).json()
    assert c["status"] == "ready"
    c = api.post(
        f"/v1/claims/{c['id']}/transition", {"to_status": "submitted_by_user", "external_claim_ref": "ST-555"}
    ).json()
    assert c["status"] == "submitted_by_user" and c["external_claim_ref"] == "ST-555"
    bad = api.post(f"/v1/claims/{c['id']}/transition", {"to_status": "started"})
    assert bad.status_code == 409 and bad.json()["type"].endswith("invalid-transition")
    c = api.post(f"/v1/claims/{c['id']}/transition", {"to_status": "paid", "amount_paid_cents": 48250}).json()
    assert c["status"] == "paid" and [e["to_status"] for e in c["events"]][-1] == "paid"
    assert api.get(f"/v1/matches/{mid}").json()["status"] == "claimed"
    listed = api.get(f"/v1/matches/{mid}").json()["amount_cents"]  # claimed matches stay viewable
    assert listed and api.c.get("/v1/metrics/public").json()["user_reported_recovered_cents"] >= min(
        48250, listed
    )
    # same match → same claim (no duplicates)
    again = api.post("/v1/claims", {"kind": "property", "match_id": mid}, idem=True).json()
    assert again["id"] == c["id"]


def test_system_cannot_be_requested_by_user(unlocked):
    api, mid = unlocked
    cid = api.post("/v1/claims", {"kind": "property", "match_id": mid}, idem=True).json()["id"]
    # 'ready', 'abandoned', 'expired' are not user-settable (schema forbids them)
    for s in ("ready", "abandoned", "expired"):
        assert api.post(f"/v1/claims/{cid}/transition", {"to_status": s}).status_code == 422


def test_locked_match_cannot_start_claim(make_user, records):
    api = make_user()
    setup_profile(api)
    scan(api)
    mid = api.get("/v1/matches").json()["items"][0]["id"]
    assert api.post("/v1/claims", {"kind": "property", "match_id": mid}, idem=True).status_code == 403


def test_claim_idor(unlocked, make_user):
    api, mid = unlocked
    cid = api.post("/v1/claims", {"kind": "property", "match_id": mid}, idem=True).json()["id"]
    other = make_user()
    assert other.get(f"/v1/claims/{cid}").status_code == 404
    assert other.post(f"/v1/claims/{cid}/transition", {"to_status": "submitted_by_user"}).status_code == 404
    assert other.post(f"/v1/claims/{cid}/checklist", {"item": "photo_id", "done": True}).status_code == 404
    assert other.post(f"/v1/claims/{cid}/proof-upload-url").status_code == 404
    assert other.post("/v1/claims", {"kind": "property", "match_id": mid}, idem=True).status_code == 404
    assert other.get("/v1/claims").json()["items"] == []


def test_proof_upload(unlocked):
    api, mid = unlocked
    cid = api.post("/v1/claims", {"kind": "property", "match_id": mid}, idem=True).json()["id"]
    assert api.post(f"/v1/claims/{cid}/proof-upload-url").status_code == 409
    api.post(f"/v1/claims/{cid}/transition", {"to_status": "submitted_by_user"})
    url = api.post(f"/v1/claims/{cid}/proof-upload-url").json()["url"]
    path = url.split("localhost:8000")[1]
    assert api.c.put(path, content=b"not a pdf", headers=api.h()).status_code == 415
    assert api.c.put(path, content=b"%PDF-1.4 test", headers=api.h()).status_code == 200
    assert api.c.put(path.replace("sig=", "sig=x"), content=b"%PDF", headers=api.h()).status_code == 403


def test_settlement_feed_and_eligibility(make_user):
    from mb_core.db.models import User
    from mb_core.db.session import session_scope
    from sqlalchemy import select

    from tools.seed import _user, seed_settlements

    with session_scope() as s:
        seed_settlements(s, _user(s, "reviewer@example.com", "ops").id)
    api = make_user()
    setup_profile(api)
    feed = api.get("/v1/settlements").json()
    assert len(feed["items"]) == 3 and feed["hidden_count"] > 0  # free: top 3
    slug = feed["items"][0]["slug"]
    d = api.get(f"/v1/settlements/{slug}").json()
    assert d["criteria"] and d["logic"] == "all"
    answers = {c["id"]: "yes" for c in d["criteria"]}
    res = api.post(f"/v1/settlements/{slug}/answers", {"answers": answers}).json()
    assert res["result"] in ("eligible", "likely_proof_needed") and res["claim_url"].startswith("https://")
    no = api.post(f"/v1/settlements/{slug}/answers", {"answers": {k: "no" for k in answers}}).json()
    assert no["result"] == "not_eligible" and no["claim_url"] is None
    assert api.post(f"/v1/settlements/{slug}/answers", {"answers": {"zzz": "yes"}}).status_code == 422
    assert api.get("/v1/settlements/does-not-exist").status_code == 404
    c = api.post("/v1/claims", {"kind": "settlement", "settlement_slug": slug}, idem=True).json()
    assert c["kind"] == "settlement" and c["official_url"].startswith("https://example.com")
    subscribe(api)
    assert api.get("/v1/settlements").json()["hidden_count"] == 0
    with session_scope() as s:
        assert s.scalars(select(User).where(User.email == "reviewer@example.com")).first()


def test_state_rules_and_other_places(make_user):
    api = make_user()
    setup_profile(api)
    r = api.c.get("/v1/state-rules/ca").json()
    assert r["state"] == "CA" and "photo_id" in r["documents_required"]
    assert api.c.get("/v1/state-rules/ZZ").status_code == 404
    places = api.get("/v1/other-places").json()
    assert places and all(p["url"].startswith("https://") for p in places)
    assert not any(p["code"] == "CA_SCO" for p in places)


def _set_user(api, **cols):
    import uuid

    from mb_core.db.models import User
    from mb_core.db.session import session_scope

    with session_scope() as s:
        u = s.get(User, uuid.UUID(api.user_id))
        for k, v in cols.items():
            setattr(u, k, v)


def test_claim_details_follow_the_access_policy(unlocked):
    """Review finding: claim copy_fields used to ignore the match's access decision."""
    api, mid = unlocked
    c = api.post("/v1/claims", {"kind": "property", "match_id": mid}, idem=True).json()
    assert any(f["label"] == "Property ID" for f in c["copy_fields"])

    # A lapsed plan keeps the record the user already started claiming (unlocked_at is set)...
    _set_user(api, plan="free", free_full_claim_used=True)
    assert api.get(f"/v1/claims/{c['id']}").json()["copy_fields"]
    others = [m for m in api.get("/v1/matches?tier=likely").json()["items"] if m["id"] != mid]
    assert others and all(m["locked"] for m in others)

    # ...but losing identity verification hides details everywhere, including the claim and list.
    _set_user(api, idv_status="failed")
    assert api.get(f"/v1/claims/{c['id']}").json()["copy_fields"] == []
    assert all(x["copy_fields"] == [] for x in api.get("/v1/claims").json()["items"])


def test_paid_claim_keeps_its_details(unlocked):
    api, mid = unlocked
    c = api.post("/v1/claims", {"kind": "property", "match_id": mid}, idem=True).json()
    api.post(f"/v1/claims/{c['id']}/transition", {"to_status": "submitted_by_user"})
    c = api.post(f"/v1/claims/{c['id']}/transition", {"to_status": "paid", "amount_paid_cents": 100}).json()
    assert c["status"] == "paid" and c["copy_fields"]


def test_export_redacts_locked_matches(make_user, records):
    """Review finding: the data export bypassed redaction for locked matches."""
    import uuid

    from mb_core.db.models import User
    from mb_core.db.session import session_scope
    from mb_workers.account import export_payload

    api = make_user()
    setup_profile(api)
    scan(api)
    with session_scope() as s:
        data = export_payload(s, s.get(User, uuid.UUID(api.user_id)))
    assert data["matches"]
    for m in data["matches"]:
        assert m["details_hidden"] is True
        assert "source_property_id" not in m and "record_id" not in m
        assert set(m["evidence"]) <= {"explain", "name_variant"}

    verify(api)
    subscribe(api)
    with session_scope() as s:
        data = export_payload(s, s.get(User, uuid.UUID(api.user_id)))
    likely = [m for m in data["matches"] if m["tier"] == "likely"]
    assert likely and all(m.get("source_property_id") for m in likely)


def test_public_recovered_metric_is_capped_and_ignores_settlements(unlocked, make_user, client):
    """Review finding: any user could add $10M per settlement claim to the public metric."""
    api, mid = unlocked

    def recovered():
        return client.get("/v1/metrics/public").json().get("user_reported_recovered_cents", 0)

    before = recovered()
    c = api.post("/v1/claims", {"kind": "property", "match_id": mid}, idem=True).json()
    listed = [m for m in api.get("/v1/matches?tier=likely").json()["items"] if m["id"] == mid][0][
        "amount_cents"
    ]
    api.post(f"/v1/claims/{c['id']}/transition", {"to_status": "submitted_by_user"})
    api.post(f"/v1/claims/{c['id']}/transition", {"to_status": "paid", "amount_paid_cents": 1_000_000_000})
    assert recovered() - before == listed  # capped at the state's listed amount

    slug = api.get("/v1/settlements").json()["items"][0]["slug"]
    s = api.post("/v1/claims", {"kind": "settlement", "settlement_slug": slug}, idem=True).json()
    api.post(f"/v1/claims/{s['id']}/transition", {"to_status": "submitted_by_user"})
    api.post(f"/v1/claims/{s['id']}/transition", {"to_status": "paid", "amount_paid_cents": 1_000_000_000})
    assert recovered() - before == listed
