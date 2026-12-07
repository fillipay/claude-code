from __future__ import annotations

from fastapi import APIRouter
from mb_core.config import get_settings
from mb_core.db.models import Subscription
from sqlalchemy import select

from mb_api.deps.auth import DB, CurrentUser
from mb_api.deps.ratelimit import hit
from mb_api.errors import Problem
from mb_api.schemas import CheckoutIn, UrlOut
from mb_api.services import stripe_gateway
from mb_api.services.audit import audit

router = APIRouter(prefix="/v1", tags=["billing"])


@router.post("/idv/session", response_model=UrlOut)
def idv_session(user: CurrentUser, db: DB) -> UrlOut:
    if user.idv_status == "verified":
        raise Problem(409, "Already verified")
    hit(f"idv:{user.id}", get_settings().idv_rate_per_day, 86400)
    s = stripe_gateway.create_identity_session(get_settings(), user.id)
    user.idv_status, user.idv_provider_ref = "pending", s["id"]
    audit(db, user.id, user.role, "idv.session_created", "user", str(user.id))
    return UrlOut(url=s["url"], session_id=s["id"])


@router.post("/billing/checkout", response_model=UrlOut)
def checkout(body: CheckoutIn, user: CurrentUser) -> UrlOut:
    if user.plan != "free":
        raise Problem(409, "You already have a subscription")
    s = stripe_gateway.create_checkout(get_settings(), user.id, user.email, body.plan)
    return UrlOut(url=s["url"], session_id=s["id"])


@router.post("/billing/portal", response_model=UrlOut)
def portal(user: CurrentUser, db: DB) -> UrlOut:
    sub = db.scalars(
        select(Subscription).where(Subscription.user_id == user.id).order_by(Subscription.updated_at.desc())
    ).first()
    if sub is None:
        raise Problem(404, "No subscription")
    return UrlOut(url=stripe_gateway.create_portal(get_settings(), sub.stripe_customer_id))
