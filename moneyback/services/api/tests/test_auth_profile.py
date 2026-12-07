from helpers import setup_profile


def test_requires_auth(client):
    assert client.get("/v1/me").status_code == 401
    r = client.get("/v1/me", headers={"Authorization": "Bearer nope"})
    assert r.status_code == 401
    assert r.headers["content-type"].startswith("application/problem+json")


def test_healthz_and_headers(client):
    r = client.get("/v1/healthz")
    assert r.status_code == 200 and r.json() == {"status": "ok"}
    assert r.headers["X-Content-Type-Options"] == "nosniff"


def test_dev_login_rejects_non_example_email(client):
    not_example = "someone" + "@" + "gmail.test"
    assert client.post("/v1/dev/login", json={"email": not_example}).status_code == 422


def test_me_and_profile_crud(make_user):
    api = make_user()
    me = api.get("/v1/me").json()
    assert me["plan"] == "free" and me["idv_status"] == "none" and me["profile_complete"] is False
    setup_profile(api)
    prof = api.get("/v1/me/profile").json()
    assert prof["names"][0]["last_name"] == "Quillfeather"
    assert prof["completeness_score"] >= 80
    assert api.get("/v1/me").json()["profile_complete"] is True
    # second legal name refused
    assert api.post("/v1/me/profile/names", {"kind": "legal", "last_name": "X"}).status_code == 409
    # former name add + edit + delete
    nid = api.post(
        "/v1/me/profile/names", {"kind": "former", "first_name": "Maya", "last_name": "Smith"}
    ).json()["id"]
    assert (
        api.patch(
            f"/v1/me/profile/names/{nid}", {"kind": "former", "first_name": "Maya", "last_name": "Smyth"}
        ).json()["last_name"]
        == "Smyth"
    )
    assert api.delete(f"/v1/me/profile/names/{nid}").status_code == 204
    legal = prof["names"][0]["id"]
    assert api.delete(f"/v1/me/profile/names/{legal}").status_code == 409
    # validation
    bad = api.post(
        "/v1/me/profile/addresses", {"city": "X", "state": "California", "from_year": 2020, "to_year": 2010}
    )
    assert bad.status_code == 422 and bad.json()["title"] == "Validation failed"
    assert (
        api.put("/v1/me/profile", {"birth_year": 1990, "birth_month": 5, "scan_nationwide": False}).json()[
            "birth_month"
        ]
        == 5
    )
    # unknown fields are rejected (extra=forbid): no SSN smuggling
    assert api.put("/v1/me/profile", {"ssn": "x"}).status_code == 422


def test_profile_subresource_idor(make_user):
    a, b = make_user(), make_user()
    setup_profile(a)
    prof = a.get("/v1/me/profile").json()
    name_id, addr_id, ent_id = prof["names"][0]["id"], prof["addresses"][0]["id"], prof["entities"][0]["id"]
    assert (
        b.patch(f"/v1/me/profile/names/{name_id}", {"kind": "legal", "last_name": "Hijack"}).status_code
        == 404
    )
    assert b.delete(f"/v1/me/profile/addresses/{addr_id}").status_code == 404
    assert b.patch(f"/v1/me/profile/addresses/{addr_id}", {"city": "X", "state": "CA"}).status_code == 404
    assert b.patch(f"/v1/me/profile/entities/{ent_id}", {"kind": "bank", "name": "X"}).status_code == 404
    assert b.delete(f"/v1/me/profile/entities/{ent_id}").status_code == 404
    assert a.get("/v1/me/profile").json()["names"][0]["last_name"] == "Quillfeather"


def test_prefs_and_consents(make_user):
    api = make_user()
    assert api.get("/v1/me/notification-prefs").json()["email_new_matches"] is True
    # SMS requires explicit consent first (R10)
    r = api.put("/v1/me/notification-prefs", {"sms_enabled": True})
    assert r.status_code == 409
    assert (
        api.post("/v1/me/consents", {"kind": "sms", "version": "2026-12", "granted": True}).status_code == 201
    )
    assert api.put("/v1/me/notification-prefs", {"sms_enabled": True}).json()["sms_enabled"] is True
    api.post("/v1/me/consents", {"kind": "marketing_email", "version": "2026-12", "granted": True})
    assert api.get("/v1/me/notification-prefs").json()["email_marketing"] is True


def test_name_change_rate_limit(make_user):
    api = make_user()
    api.post("/v1/me/profile/names", {"kind": "legal", "first_name": "A", "last_name": "B"})
    codes = [
        api.post(
            "/v1/me/profile/names", {"kind": "nickname", "first_name": f"N{i}", "last_name": "B"}
        ).status_code
        for i in range(21)
    ]
    assert codes[-1] == 429
