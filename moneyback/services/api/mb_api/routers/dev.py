"""Local-only helpers that stand in for Clerk/Stripe hosted pages. Not mounted in staging/production."""

from __future__ import annotations

import hashlib
import json

import jwt
from fastapi import APIRouter
from mb_core.config import get_settings
from pydantic import BaseModel

from mb_api.deps.auth import DB, CurrentUser, Principal, mint_dev_token, provision_user
from mb_api.errors import Problem
from mb_api.schemas import DevLoginIn, TokenOut
from mb_api.services import stripe_gateway
from mb_api.services.billing import handle_event

router = APIRouter(prefix="/v1/dev", tags=["dev"], include_in_schema=False)


@router.post("/login", response_model=TokenOut)
def dev_login(body: DevLoginIn, db: DB) -> TokenOut:
    settings = get_settings()
    sub = "dev_" + hashlib.sha256(body.email.encode()).hexdigest()[:20]
    token = mint_dev_token(settings, sub, body.email, mfa=body.mfa)
    claims = jwt.decode(token, options={"verify_signature": False})  # just minted above
    user = provision_user(db, Principal(sub=sub, email=body.email, mfa=body.mfa, claims=claims))
    if body.role != "user" and user.role == "user":
        user.role = body.role
    return TokenOut(token=token, user_id=user.id)


class FakeIdvIn(BaseModel):
    session_id: str
    outcome: str = "verified"
    verified_name: str | None = None


@router.post("/idv/complete")
def fake_idv(body: FakeIdvIn, user: CurrentUser, db: DB) -> dict[str, str]:
    s = get_settings()
    if s.idv_provider != "fake":
        raise Problem(404, "Not found")
    if user.idv_provider_ref != body.session_id:
        raise Problem(404, "Session not found")
    t = (
        "identity.verification_session.verified"
        if body.outcome == "verified"
        else "identity.verification_session.requires_input"
    )
    event = json.loads(
        stripe_gateway.fake_event(
            t,
            {
                "id": body.session_id,
                "metadata": {"user_id": str(user.id)},
                "_fake_verified_name": body.verified_name,
            },
        )
    )
    return {"result": handle_event(db, s, event)}


class FakeCheckoutIn(BaseModel):
    session_id: str
    plan: str = "plus_monthly"


@router.post("/checkout/complete")
def fake_checkout(body: FakeCheckoutIn, user: CurrentUser, db: DB) -> dict[str, str]:
    s = get_settings()
    if s.billing_provider != "fake":
        raise Problem(404, "Not found")
    event = json.loads(
        stripe_gateway.fake_event(
            "checkout.session.completed",
            {
                "id": body.session_id,
                "client_reference_id": str(user.id),
                "customer": f"cus_fake_{str(user.id)[:8]}",
                "subscription": f"sub_fake_{body.session_id[-12:]}",
                "metadata": {"plan": body.plan},
            },
        )
    )
    return {"result": handle_event(db, s, event)}


@router.get("/outbox")
def outbox(user: CurrentUser) -> list[dict[str, str]]:
    from pathlib import Path

    out = []
    for p in sorted(Path(".data/outbox").glob("*.json")):
        msg = json.loads(p.read_text())
        if msg.get("to") == user.email:
            out.append(msg)
    return out
