from __future__ import annotations

from typing import Any

from conftest import Api


def setup_profile(
    api: Api,
    first: str = "Maya",
    middle: str | None = "R",
    last: str = "Quillfeather",
    street: str = "742 Elm St",
    city: str = "Oakland",
    state: str = "CA",
    zip5: str = "94601",
    years: tuple[int, int] = (2014, 2017),
    entity: str | None = "Example Savings Bank",
) -> None:
    assert (
        api.post(
            "/v1/me/profile/names",
            {"kind": "legal", "first_name": first, "middle_name": middle, "last_name": last},
        ).status_code
        == 201
    )
    assert (
        api.post(
            "/v1/me/profile/addresses",
            {
                "line1": street,
                "city": city,
                "state": state,
                "postal_code": zip5,
                "from_year": years[0],
                "to_year": years[1],
            },
        ).status_code
        == 201
    )
    if entity:
        assert api.post("/v1/me/profile/entities", {"kind": "bank", "name": entity}).status_code == 201


def scan(api: Api) -> dict[str, Any]:
    r = api.post("/v1/scans", idem=True)
    assert r.status_code == 202, r.text
    r2 = api.get(f"/v1/scans/{r.json()['id']}")
    assert r2.json()["status"] == "done", r2.json()
    return dict(r2.json())


def verify(api: Api, name: str = "Maya Quillfeather") -> None:
    s = api.post("/v1/idv/session").json()
    r = api.post("/v1/dev/idv/complete", {"session_id": s["session_id"], "verified_name": name})
    assert r.status_code == 200, r.text


def subscribe(api: Api) -> None:
    s = api.post("/v1/billing/checkout", {"plan": "plus_monthly"}).json()
    assert api.post("/v1/dev/checkout/complete", {"session_id": s["session_id"]}).status_code == 200
