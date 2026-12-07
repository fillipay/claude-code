import pytest
from helpers import scan, setup_profile, subscribe, verify

LOCKED_NULL = ("holder_name", "source_property_id", "record_url", "amount_cents", "owner_name")


@pytest.fixture
def maya(make_user, records):
    api = make_user()
    setup_profile(api)
    scan(api)
    return api


def test_scan_requires_complete_profile_and_idempotency(make_user):
    api = make_user()
    assert api.post("/v1/scans", idem=True).status_code == 409
    assert api.post("/v1/scans").status_code == 400  # Idempotency-Key required


def test_scan_finds_planted_records_and_rejects_lookalikes(maya):
    items = maya.get("/v1/matches").json()["items"]
    by_tier = {m["tier"] for m in items}
    assert "likely" in by_tier
    assert len([m for m in items if m["tier"] == "likely"]) == 2
    summary = maya.get("/v1/matches/summary").json()
    assert summary["likely"] == 2 and summary["at_least_cents"] > 0
    assert summary["at_least_display"] == f"At least ${summary['at_least_cents'] // 100:,} found"


def test_redaction_contract_for_free_unverified(maya):
    for m in maya.get("/v1/matches").json()["items"]:
        assert m["locked"] is True and m["free_claim_disclosure"] is True
        for f in LOCKED_NULL:
            assert m[f] is None, f
        assert set(m["evidence"]) <= {"explain", "name_variant"}
        assert "$" in m["value_display"] or m["value_display"] == "Amount not listed"
        assert "." not in m["value_display"]  # band, never exact cents
        assert "claim it for free directly from the state" in m["disclosure_text"]


def test_free_claim_unlock_once(maya):
    likely = [m for m in maya.get("/v1/matches").json()["items"] if m["tier"] == "likely"]
    mid = likely[0]["id"]
    assert maya.post(f"/v1/matches/{mid}/unlock").json()["lock_reason"] == "idv_required"
    verify(maya)
    detail = maya.get(f"/v1/matches/{mid}").json()
    assert detail["locked"] and detail["can_unlock_with_free_claim"]
    unlocked = maya.post(f"/v1/matches/{mid}/unlock").json()
    assert unlocked["locked"] is False and unlocked["holder_name"] and unlocked["source_property_id"]
    assert unlocked["amount_cents"] is not None and "." in unlocked["value_display"]
    other = likely[1]["id"]
    r = maya.post(f"/v1/matches/{other}/unlock")
    assert r.status_code == 403
    assert maya.get("/v1/me").json()["free_full_claim_used"] is True


def test_plus_subscriber_sees_full_detail(maya):
    verify(maya)
    subscribe(maya)
    assert maya.get("/v1/me").json()["plan"] == "plus"
    items = maya.get("/v1/matches?tier=likely").json()["items"]
    assert all(not m["locked"] for m in items)


def test_idv_name_mismatch_blocks_unlock(maya):
    verify(maya, name="Someone Else")
    subscribe(maya)
    m = maya.get("/v1/matches?tier=likely").json()["items"][0]
    assert m["locked"] and m["lock_reason"] == "idv_name_mismatch"


def test_former_name_attack_is_blocked(make_user, records):
    """ADR-0001: verified as Maya, adds Robert's surname as 'former' → Robert's record stays locked."""
    api = make_user()
    setup_profile(api)
    api.post("/v1/me/profile/names", {"kind": "former", "first_name": "Bob", "last_name": "Thistlewood"})
    api.post(
        "/v1/me/profile/addresses",
        {
            "line1": "18 Harbor Rd",
            "city": "Albany",
            "state": "NY",
            "postal_code": "12207",
            "from_year": 2005,
            "to_year": 2012,
        },
    )
    scan(api)
    verify(api)
    subscribe(api)
    ny = [m for m in api.get("/v1/matches?state=NY").json()["items"]]
    assert ny, "expected the NY record to match the former name"
    assert all(m["locked"] and m["lock_reason"] == "name_needs_support_review" for m in ny)
    assert all(m["holder_name"] is None for m in ny)


def test_verdict_dismiss_and_never_resurrect(maya):
    items = maya.get("/v1/matches").json()["items"]
    target = [m for m in items if m["tier"] == "possible"][0]["id"]
    r = maya.post(f"/v1/matches/{target}/verdict", {"verdict": "not_mine"})
    assert r.json()["status"] == "dismissed"
    assert target not in [m["id"] for m in maya.get("/v1/matches").json()["items"]]
    scan(maya)
    assert target not in [m["id"] for m in maya.get("/v1/matches").json()["items"]]
    assert target in [m["id"] for m in maya.get("/v1/matches?include_dismissed=true").json()["items"]]


def test_match_endpoints_idor(maya, make_user):
    other = make_user()
    mid = maya.get("/v1/matches").json()["items"][0]["id"]
    assert other.get(f"/v1/matches/{mid}").status_code == 404
    assert other.post(f"/v1/matches/{mid}/verdict", {"verdict": "mine"}).status_code == 404
    assert other.post(f"/v1/matches/{mid}/unlock").status_code == 404
    sid = maya.get("/v1/scans/latest").json()["id"]
    assert other.get(f"/v1/scans/{sid}").status_code == 404
    assert other.get("/v1/matches").json()["items"] == []


def test_pagination(maya):
    first = maya.get("/v1/matches?limit=1").json()
    assert len(first["items"]) == 1 and first["next_cursor"]
    second = maya.get(f"/v1/matches?limit=1&cursor={first['next_cursor']}").json()
    assert second["items"][0]["id"] != first["items"][0]["id"]
    assert maya.get("/v1/matches?cursor=!!!").status_code == 400


def test_idempotent_scan_replay(maya):
    h = maya.idem()
    r1 = maya.c.post("/v1/scans", headers=h)
    r2 = maya.c.post("/v1/scans", headers=h)
    assert r1.json()["id"] == r2.json()["id"] and r2.headers.get("Idempotent-Replayed") == "true"


def test_scan_rate_limit(maya):
    codes = [maya.post("/v1/scans", idem=True).status_code for _ in range(11)]
    assert 429 in codes


def _ny_former_setup(make_user, former_first, former_last):
    api = make_user()
    setup_profile(api)
    nid = api.post(
        "/v1/me/profile/names", {"kind": "former", "first_name": former_first, "last_name": former_last}
    ).json()["id"]
    api.post(
        "/v1/me/profile/addresses",
        {
            "line1": "18 Harbor Rd",
            "city": "Albany",
            "state": "NY",
            "postal_code": "12207",
            "from_year": 2005,
            "to_year": 2012,
        },
    )
    sup = make_user(role="support", mfa=True)
    r = sup.post(f"/v1/admin/support/names/{nid}/verify-former", {"reason": "court order reviewed"})
    assert r.status_code == 200
    return api, nid


def _ny_matches(api):
    scan(api)
    verify(api)
    subscribe(api)
    ny = api.get("/v1/matches?state=NY").json()["items"]
    assert ny, "expected the NY record to match the former name"
    return ny


def test_verified_former_name_unlocks(make_user, records):
    api, _ = _ny_former_setup(make_user, "Robert", "Thistlewood")
    assert any(not m["locked"] for m in _ny_matches(api))


def test_editing_a_verified_former_name_voids_verification(make_user, records):
    """Review finding: a verified former name could be PATCHed into someone else's name."""
    api, nid = _ny_former_setup(make_user, "Maya", "Oldname")
    r = api.patch(
        f"/v1/me/profile/names/{nid}", {"kind": "former", "first_name": "Bob", "last_name": "Thistlewood"}
    )
    assert r.status_code == 200 and r.json()["former_verified"] is False
    assert all(m["locked"] and m["holder_name"] is None for m in _ny_matches(api))


def test_verified_former_surname_does_not_unlock_other_first_names(make_user, records):
    """Review finding: verification of 'Jane Thistlewood' must not cover an unverified 'Bob Thistlewood'."""
    api, _ = _ny_former_setup(make_user, "Jane", "Thistlewood")
    api.post("/v1/me/profile/names", {"kind": "former", "first_name": "Bob", "last_name": "Thistlewood"})
    assert all(m["locked"] and m["holder_name"] is None for m in _ny_matches(api))
