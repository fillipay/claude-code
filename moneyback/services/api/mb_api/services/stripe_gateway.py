"""Stripe Billing + Identity. Real HTTP in 'stripe' mode (mocked with respx in tests);
'fake' mode builds Stripe-shaped events and feeds them through the SAME webhook handler."""

from __future__ import annotations

import hashlib
import hmac
import json
import time
import uuid
from typing import Any

import httpx
from mb_core.config import Settings

from mb_api.errors import Problem

STRIPE_API = "https://api.stripe.com/v1"
SIG_TOLERANCE_S = 300


def verify_stripe_signature(payload: bytes, header: str | None, secret: str, now: int | None = None) -> None:
    if not header:
        raise Problem(400, "Missing Stripe-Signature")
    parts = dict(p.split("=", 1) for p in header.split(",") if "=" in p)
    sigs = [v for k, v in (p.split("=", 1) for p in header.split(",") if "=" in p) if k == "v1"]
    try:
        ts = int(parts.get("t", ""))
    except ValueError as e:
        raise Problem(400, "Bad Stripe-Signature") from e
    if abs((now or int(time.time())) - ts) > SIG_TOLERANCE_S:
        raise Problem(400, "Stale Stripe-Signature")
    expected = hmac.new(secret.encode(), f"{ts}.".encode() + payload, hashlib.sha256).hexdigest()
    if not any(hmac.compare_digest(expected, s) for s in sigs):
        raise Problem(400, "Invalid Stripe-Signature")


def sign_stripe_payload(payload: bytes, secret: str, ts: int | None = None) -> str:
    ts = ts or int(time.time())
    sig = hmac.new(secret.encode(), f"{ts}.".encode() + payload, hashlib.sha256).hexdigest()
    return f"t={ts},v1={sig}"


def _post(settings: Settings, path: str, data: dict[str, str]) -> dict[str, Any]:
    r = httpx.post(f"{STRIPE_API}/{path}", data=data, auth=(settings.stripe_secret_key, ""), timeout=15)
    if r.status_code >= 400:
        raise Problem(502, "Payment provider error")
    out: dict[str, Any] = r.json()
    return out


def create_checkout(settings: Settings, user_id: uuid.UUID, email: str, plan: str) -> dict[str, str]:
    price = getattr(settings, f"stripe_price_{plan}")
    if settings.billing_provider == "fake":
        sid = f"cs_fake_{uuid.uuid4().hex[:16]}"
        return {"url": f"{settings.web_base_url}/dev/checkout?session={sid}&plan={plan}", "id": sid}
    s = _post(
        settings,
        "checkout/sessions",
        {
            "mode": "subscription",
            "line_items[0][price]": price,
            "line_items[0][quantity]": "1",
            "client_reference_id": str(user_id),
            "customer_email": email,
            "metadata[plan]": plan,
            "success_url": f"{settings.web_base_url}/settings/billing?status=success",
            "cancel_url": f"{settings.web_base_url}/settings/billing?status=cancel",
        },
    )
    return {"url": str(s["url"]), "id": str(s["id"])}


def create_portal(settings: Settings, customer_id: str) -> str:
    if settings.billing_provider == "fake":
        return f"{settings.web_base_url}/settings/billing?portal=fake"
    s = _post(
        settings,
        "billing_portal/sessions",
        {"customer": customer_id, "return_url": f"{settings.web_base_url}/settings/billing"},
    )
    return str(s["url"])


def create_identity_session(settings: Settings, user_id: uuid.UUID) -> dict[str, str]:
    if settings.idv_provider == "fake":
        sid = f"vs_fake_{uuid.uuid4().hex[:16]}"
        return {"url": f"{settings.web_base_url}/verify?fake_session={sid}", "id": sid}
    s = _post(
        settings,
        "identity/verification_sessions",
        {
            "type": "document",
            "metadata[user_id]": str(user_id),
            "return_url": f"{settings.web_base_url}/verify?return=1",
        },
    )
    return {"url": str(s["url"]), "id": str(s["id"])}


def fetch_verified_name(settings: Settings, session_id: str) -> str | None:
    """Only first/last name are read from verified_outputs (R7/R8: never DOB, ID number, images)."""
    if settings.idv_provider == "fake":
        return None
    r = httpx.get(
        f"{STRIPE_API}/identity/verification_sessions/{session_id}",
        params={"expand[]": "verified_outputs"},
        auth=(settings.stripe_secret_key, ""),
        timeout=15,
    )
    if r.status_code >= 400:
        raise Problem(502, "Identity provider error")
    vo = r.json().get("verified_outputs") or {}
    name = " ".join(x for x in (vo.get("first_name"), vo.get("last_name")) if x)
    return name or None


def fake_event(type_: str, obj: dict[str, Any]) -> bytes:
    return json.dumps(
        {
            "id": f"evt_fake_{uuid.uuid4().hex[:16]}",
            "created": int(time.time()),
            "type": type_,
            "data": {"object": obj},
        }
    ).encode()
