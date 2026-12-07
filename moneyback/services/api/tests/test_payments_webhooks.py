import base64
import json
import time

from helpers import setup_profile
from mb_api.services.stripe_gateway import sign_stripe_payload
from mb_api.services.svix import sign_svix


def _post_stripe(client, event, secret="whsec_dev_only", sig=None):
    body = json.dumps(event).encode()
    return client.post(
        "/webhooks/stripe",
        content=body,
        headers={
            "Stripe-Signature": sig or sign_stripe_payload(body, secret),
            "Content-Type": "application/json",
        },
    )


def test_stripe_signature_required(client):
    ev = {"id": "evt_1", "type": "ping", "data": {"object": {}}}
    assert _post_stripe(client, ev, secret="wrong").status_code == 400
    old = sign_stripe_payload(json.dumps(ev).encode(), "whsec_dev_only", ts=int(time.time()) - 3600)
    assert _post_stripe(client, ev, sig=old).status_code == 400
    assert client.post("/webhooks/stripe", content=b"{}").status_code == 400


def test_stripe_checkout_and_subscription_lifecycle(client, make_user):
    api = make_user()
    ev = {
        "id": "evt_checkout_1",
        "type": "checkout.session.completed",
        "data": {
            "object": {
                "client_reference_id": api.user_id,
                "customer": "cus_x",
                "subscription": "sub_x1",
                "metadata": {"plan": "plus_annual"},
            }
        },
    }
    assert _post_stripe(client, ev).json()["result"] == "processed"
    assert _post_stripe(client, ev).json()["result"] == "duplicate"  # idempotent
    assert api.get("/v1/me").json()["plan"] == "plus"
    failed = {
        "id": "evt_inv_1",
        "type": "invoice.payment_failed",
        "data": {"object": {"subscription": "sub_x1"}},
    }
    assert _post_stripe(client, failed).json()["result"] == "processed"
    deleted = {
        "id": "evt_sub_del",
        "type": "customer.subscription.deleted",
        "data": {"object": {"id": "sub_x1", "status": "canceled"}},
    }
    _post_stripe(client, deleted)
    assert api.get("/v1/me").json()["plan"] == "free"  # BR5
    assert api.post("/v1/billing/portal").status_code == 200


def test_identity_events(client, make_user):
    api = make_user()
    for t, expect in (("processing", "pending"), ("requires_input", "failed")):
        ev = {
            "id": f"evt_idv_{t}_{api.user_id}",
            "type": f"identity.verification_session.{t}",
            "data": {"object": {"id": "vs_1", "metadata": {"user_id": api.user_id}}},
        }
        _post_stripe(client, ev)
        assert api.get("/v1/me").json()["idv_status"] == expect


def test_idv_session_rate_limit_and_already_verified(make_user):
    api = make_user()
    codes = [api.post("/v1/idv/session").status_code for _ in range(6)]
    assert codes[:5] == [200] * 5 and codes[5] == 429


def test_checkout_rejects_existing_plan(make_user):
    api = make_user()
    s = api.post("/v1/billing/checkout", {"plan": "plus_monthly"}).json()
    api.post("/v1/dev/checkout/complete", {"session_id": s["session_id"]})
    assert api.post("/v1/billing/checkout", {"plan": "plus_monthly"}).status_code == 409


def test_clerk_webhook(client, monkeypatch):
    from mb_core.config import get_settings

    secret = "whsec_" + base64.b64encode(b"clerk-test-secret").decode()
    monkeypatch.setattr(get_settings(), "clerk_webhook_secret", secret)
    payload = json.dumps(
        {
            "type": "user.created",
            "data": {
                "id": "user_clerk_1",
                "primary_email_address_id": "e1",
                "email_addresses": [{"id": "e1", "email_address": "clerk1@example.com"}],
            },
        }
    ).encode()
    ts = str(int(time.time()))
    h = {"svix-id": "msg_1", "svix-timestamp": ts, "svix-signature": sign_svix(payload, "msg_1", ts, secret)}
    assert client.post("/webhooks/clerk", content=payload, headers=h).json()["result"] == "processed"
    h["svix-signature"] = "v1,bad"
    assert client.post("/webhooks/clerk", content=payload, headers=h).status_code == 400
    dele = json.dumps({"type": "user.deleted", "data": {"id": "user_clerk_1"}}).encode()
    h2 = {"svix-id": "msg_2", "svix-timestamp": ts, "svix-signature": sign_svix(dele, "msg_2", ts, secret)}
    assert client.post("/webhooks/clerk", content=dele, headers=h2).json()["result"] == "processed"
    from mb_core.db.models import User
    from mb_core.db.session import session_scope
    from sqlalchemy import select

    with session_scope() as s:
        assert s.scalars(select(User).where(User.clerk_user_id == "user_clerk_1")).first() is None


def test_export_and_delete(make_user, client):
    api = make_user()
    setup_profile(api)
    r = api.post("/v1/me/export", idem=True)
    assert r.status_code == 202
    import uuid

    from mb_core.db.models import DataExport
    from mb_core.db.session import session_scope
    from mb_workers.account import build_export

    tok = build_export(uuid.UUID(r.json()["id"]))
    dl = client.get(f"/v1/me/export/{r.json()['id']}/download?token={tok}")
    assert dl.status_code == 200 and dl.json()["profile"]["names"][0]["last_name"] == "Quillfeather"
    assert "clerk_user_id" not in dl.json()["user"]
    assert client.get(f"/v1/me/export/{r.json()['id']}/download?token=wrong").status_code == 404
    from mb_workers.tasks import dispatch_notifications

    dispatch_notifications()
    outbox = api.get("/v1/dev/outbox").json()
    assert any("data export" in m["subject"].lower() for m in outbox)
    assert api.post("/v1/me/delete").status_code == 202
    with session_scope() as s:
        from mb_core.db.models import User

        assert s.get(User, uuid.UUID(api.user_id)) is None
        assert s.get(DataExport, uuid.UUID(r.json()["id"])) is None


def test_stale_subscription_event_cannot_restore_plus(client, make_user):
    """Review finding: an older 'updated' retried after 'deleted' used to restore Plus."""
    api = make_user()
    now = int(time.time())
    checkout = {
        "id": "evt_co_order",
        "created": now - 100,
        "type": "checkout.session.completed",
        "data": {
            "object": {"client_reference_id": api.user_id, "customer": "cus_o", "subscription": "sub_o"}
        },
    }
    _post_stripe(client, checkout)
    deleted = {
        "id": "evt_del_order",
        "created": now,
        "type": "customer.subscription.deleted",
        "data": {"object": {"id": "sub_o", "status": "canceled"}},
    }
    assert _post_stripe(client, deleted).json()["result"] == "processed"
    late = {
        "id": "evt_upd_late",
        "created": now - 50,
        "type": "customer.subscription.updated",
        "data": {"object": {"id": "sub_o", "status": "active"}},
    }
    assert _post_stripe(client, late).json()["result"] == "stale"
    assert api.get("/v1/me").json()["plan"] == "free"
