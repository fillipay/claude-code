from __future__ import annotations

from urllib.parse import quote

from fastapi import APIRouter
from mb_core.db.models import DataSource, Profile, ProfileName, StateRule
from sqlalchemy import select, text

from mb_api.deps.auth import DB, CurrentUser
from mb_api.errors import not_found
from mb_api.schemas import OtherPlaceOut, StateRuleOut

router = APIRouter(prefix="/v1", tags=["public"])


@router.get("/healthz", include_in_schema=False)
def healthz(db: DB) -> dict[str, str]:
    db.execute(text("SELECT 1"))
    return {"status": "ok"}


@router.get("/state-rules/{state}", response_model=StateRuleOut)
def state_rule(state: str, db: DB) -> StateRuleOut:
    r = db.get(StateRule, state.upper()[:2])
    if r is None:
        raise not_found("State")
    return StateRuleOut.model_validate(r, from_attributes=True)


@router.get("/metrics/public")
def public_metrics(db: DB) -> dict[str, object]:
    """R15: marketing numbers come only from metrics_public, always labeled with a date."""
    from mb_core.db.models import MetricPublic

    m = db.get(MetricPublic, "user_reported_recovered_cents")
    return {
        "user_reported_recovered_cents": m.value if m else 0,
        "as_of": m.as_of.isoformat() if m else None,
        "label": "Users have reported recovering this amount",
    }


@router.get("/other-places", response_model=list[OtherPlaceOut])
def other_places(user: CurrentUser, db: DB) -> list[OtherPlaceOut]:
    """Deep links only (NG4). Name is prefilled only where the official URL supports it."""
    p = db.scalars(select(Profile).where(Profile.user_id == user.id)).first()
    legal = None
    if p:
        legal = db.scalars(
            select(ProfileName).where(ProfileName.profile_id == p.id, ProfileName.kind == "legal")
        ).first()
    first = quote(legal.first_name or "") if legal else ""
    last = quote(legal.last_name) if legal else ""
    out: list[OtherPlaceOut] = []
    for s in db.scalars(
        select(DataSource)
        .where(DataSource.deeplink_template.is_not(None))
        .order_by(DataSource.kind, DataSource.state)
    ):
        if s.status == "active" and s.kind == "unclaimed_property":
            continue
        url = (s.deeplink_template or "").replace("{first}", first).replace("{last}", last)
        out.append(OtherPlaceOut(code=s.code, name=s.name or s.code, state=s.state, kind=s.kind, url=url))
    return out
