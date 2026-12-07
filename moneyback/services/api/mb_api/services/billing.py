"""Applies Stripe webhook events (idempotent via stripe_events)."""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from typing import Any

from mb_core.config import Settings
from mb_core.db.models import StripeEvent, Subscription, User
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from mb_api.services import stripe_gateway
from mb_api.services.audit import audit

PLAN_TIER = {
    "plus_monthly": "plus",
    "plus_annual": "plus",
    "family_monthly": "family",
    "family_annual": "family",
}
ACTIVE = {"active", "trialing", "past_due"}


def handle_event(db: Session, settings: Settings, event: dict[str, Any]) -> str:
    inserted = db.execute(
        insert(StripeEvent)
        .values(event_id=event["id"], type=event["type"])
        .on_conflict_do_nothing()
        .returning(StripeEvent.event_id)
    ).scalar_one_or_none()
    if inserted is None:
        return "duplicate"
    obj = event["data"]["object"]
    t = event["type"]
    if t == "checkout.session.completed":
        user = db.get(User, uuid.UUID(obj["client_reference_id"]))
        if user is None:
            return "ignored"
        plan = (obj.get("metadata") or {}).get("plan", "plus_monthly")
        sub = db.scalars(
            select(Subscription).where(Subscription.stripe_subscription_id == obj.get("subscription"))
        ).first()
        if sub is None:
            sub = Subscription(
                user_id=user.id,
                stripe_customer_id=obj.get("customer") or "",
                stripe_subscription_id=obj.get("subscription"),
                plan=plan,
                status="active",
            )
            db.add(sub)
        sub.status = "active"
        user.plan = PLAN_TIER.get(plan, "plus")
        audit(db, user.id, user.role, "billing.subscribed", "user", str(user.id), {"plan": plan})
    elif t.startswith("customer.subscription."):
        sub = db.scalars(select(Subscription).where(Subscription.stripe_subscription_id == obj["id"])).first()
        if sub is None:
            return "ignored"
        # Stripe does not guarantee delivery order: never let an older event overwrite a newer
        # one, and a deleted subscription stays canceled (Stripe never revives it).
        created = event.get("created")
        if isinstance(created, int) and sub.last_event_created and created < sub.last_event_created:
            return "stale"
        if sub.status == "canceled" and not t.endswith(".deleted"):
            return "stale"
        if isinstance(created, int):
            sub.last_event_created = created
        sub.status = "canceled" if t.endswith(".deleted") else str(obj.get("status", sub.status))
        if obj.get("current_period_end"):
            sub.current_period_end = datetime.fromtimestamp(int(obj["current_period_end"]), UTC)
        user = db.get(User, sub.user_id)
        if user is not None:
            user.plan = PLAN_TIER.get(sub.plan, "plus") if sub.status in ACTIVE else "free"  # BR5
    elif t == "invoice.payment_failed":
        sub = db.scalars(
            select(Subscription).where(Subscription.stripe_subscription_id == obj.get("subscription"))
        ).first()
        if sub is not None:
            sub.status = "past_due"
    elif t.startswith("identity.verification_session."):
        user_id = (obj.get("metadata") or {}).get("user_id")
        user = db.get(User, uuid.UUID(user_id)) if user_id else None
        if user is None:
            return "ignored"
        if t.endswith(".verified"):
            name = obj.get("_fake_verified_name") if settings.idv_provider == "fake" else None
            name = name or stripe_gateway.fetch_verified_name(settings, obj["id"])
            user.idv_status = "verified" if name else "failed"
            user.idv_verified_name = name
        elif t.endswith(".requires_input") or t.endswith(".canceled"):
            user.idv_status = "failed"
        elif t.endswith(".processing"):
            user.idv_status = "pending"
        user.idv_provider_ref = obj["id"]
        audit(db, user.id, user.role, "idv.result", "user", str(user.id), {"status": user.idv_status})
    else:
        return "ignored"
    return "processed"
