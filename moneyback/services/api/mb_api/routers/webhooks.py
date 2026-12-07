from __future__ import annotations

import json

from fastapi import APIRouter, Header, Request
from mb_core.config import get_settings
from mb_core.db.models import NotificationPrefs, Profile, User
from sqlalchemy import select

from mb_api.deps.auth import DB
from mb_api.errors import Problem
from mb_api.services.billing import handle_event
from mb_api.services.stripe_gateway import verify_stripe_signature
from mb_api.services.svix import verify_svix

router = APIRouter(prefix="/webhooks", tags=["webhooks"], include_in_schema=False)


@router.post("/stripe")
async def stripe_webhook(
    request: Request, db: DB, stripe_signature: str | None = Header(default=None)
) -> dict[str, str]:
    payload = await request.body()
    verify_stripe_signature(payload, stripe_signature, get_settings().stripe_webhook_secret)
    try:
        event = json.loads(payload)
    except json.JSONDecodeError as e:
        raise Problem(400, "Invalid JSON") from e
    return {"result": handle_event(db, get_settings(), event)}


@router.post("/clerk")
async def clerk_webhook(
    request: Request,
    db: DB,
    svix_id: str | None = Header(default=None),
    svix_timestamp: str | None = Header(default=None),
    svix_signature: str | None = Header(default=None),
) -> dict[str, str]:
    payload = await request.body()
    verify_svix(payload, svix_id, svix_timestamp, svix_signature, get_settings().clerk_webhook_secret)
    event = json.loads(payload)
    data = event.get("data", {})
    if event.get("type") == "user.created":
        if db.scalars(select(User).where(User.clerk_user_id == data["id"])).first() is None:
            emails = data.get("email_addresses") or []
            primary = next(
                (e["email_address"] for e in emails if e.get("id") == data.get("primary_email_address_id")),
                emails[0]["email_address"] if emails else None,
            )
            if not primary:
                return {"result": "ignored"}
            u = User(clerk_user_id=data["id"], email=primary)
            db.add(u)
            db.flush()
            db.add(Profile(user_id=u.id))
            db.add(NotificationPrefs(user_id=u.id))
        return {"result": "processed"}
    if event.get("type") == "user.deleted":
        gone = db.scalars(select(User).where(User.clerk_user_id == data.get("id"))).first()
        if gone is not None:
            from mb_workers.tasks import purge_user

            db.commit()
            purge_user.delay(str(gone.id))
        return {"result": "processed"}
    return {"result": "ignored"}
