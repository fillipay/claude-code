"""Privacy flows (J6, §16.6): export and hard delete."""

from __future__ import annotations

import json
import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
from mb_core.config import get_settings
from mb_core.crypto import keyed_hash, new_token, sha256_hex
from mb_core.db.access import access_for
from mb_core.db.models import (
    Claim,
    Consent,
    DataExport,
    DeletionRequest,
    Match,
    NotificationPrefs,
    Profile,
    SettlementAnswer,
    Subscription,
    User,
)
from mb_core.db.session import session_scope
from mb_core.logging import log
from mb_core.storage import get_storage
from sqlalchemy import select, text

from mb_workers.notifications import service as notify

logger = logging.getLogger(__name__)


def _row(obj: Any, exclude: tuple[str, ...] = ()) -> dict[str, Any]:
    return {c.key: getattr(obj, c.key) for c in obj.__mapper__.column_attrs if c.key not in exclude}


_LOCKED_MATCH_FIELDS = ("record_id", "source_property_id", "evidence")


def _export_match(s: Any, user: User, m: Match) -> dict[str, Any]:
    """Same redaction as the API (§14.3): an export must not reveal what the match view hides."""
    row = _row(m)
    if access_for(s, user, m).unlocked:
        return row
    row = {k: v for k, v in row.items() if k not in _LOCKED_MATCH_FIELDS}
    row["evidence"] = {k: v for k, v in (m.evidence or {}).items() if k in ("explain", "name_variant")}
    row["details_hidden"] = True
    return row


def export_payload(s: Any, user: User) -> dict[str, Any]:
    p = s.scalars(select(Profile).where(Profile.user_id == user.id)).first()
    data: dict[str, Any] = {
        "generated_at": datetime.now(UTC).isoformat(),
        "user": _row(user, ("clerk_user_id", "idv_provider_ref")),
        "profile": None,
        "matches": [],
        "claims": [],
        "consents": [],
        "settlement_answers": [],
        "notification_prefs": None,
        "subscriptions": [],
    }
    if p:
        data["profile"] = _row(p) | {
            "names": [_row(x) for x in p.names],
            "addresses": [_row(x) for x in p.addresses],
            "entities": [_row(x) for x in p.entities],
        }
        data["matches"] = [
            _export_match(s, user, m) for m in s.scalars(select(Match).where(Match.profile_id == p.id))
        ]
    data["claims"] = [
        _row(c) | {"events": [_row(e) for e in c.events]}
        for c in s.scalars(select(Claim).where(Claim.user_id == user.id))
    ]
    data["consents"] = [
        _row(c, ("ip_hash",)) for c in s.scalars(select(Consent).where(Consent.user_id == user.id))
    ]
    data["settlement_answers"] = [
        _row(a) for a in s.scalars(select(SettlementAnswer).where(SettlementAnswer.user_id == user.id))
    ]
    prefs = s.get(NotificationPrefs, user.id)
    data["notification_prefs"] = _row(prefs) if prefs else None
    data["subscriptions"] = [
        _row(x, ("stripe_customer_id",))
        for x in s.scalars(select(Subscription).where(Subscription.user_id == user.id))
    ]
    return data


def build_export(export_id: uuid.UUID) -> str:
    settings = get_settings()
    with session_scope() as s:
        ex = s.get(DataExport, export_id)
        if ex is None:
            raise LookupError("export not found")
        user = s.get(User, ex.user_id, with_for_update=True)  # see purge_user
        if user is None or user.deleted_requested_at is not None:
            ex.status = "failed"
            return ""
        body = json.dumps(export_payload(s, user), default=str, indent=2).encode()
        key = f"exports/{ex.user_id}/{export_id}.json"
        get_storage().put(settings.s3_bucket_exports, key, body)
        token = new_token()
        ex.storage_key, ex.token_hash = key, sha256_hex(token.encode())
        ex.status, ex.expires_at = "ready", datetime.now(UTC) + timedelta(hours=24)
        notify.enqueue(
            s,
            user.id,
            "data_export_ready",
            f"export:{export_id}",
            {"url": f"{settings.api_base_url}/v1/me/export/{export_id}/download?token={token}"},
        )
        return token


def _external_cleanup(user: User, stripe_customer_ids: list[str]) -> dict[str, str]:
    settings = get_settings()
    out: dict[str, str] = {}
    if settings.billing_provider == "stripe" and settings.stripe_secret_key:
        for cid in stripe_customer_ids:
            try:
                httpx.delete(
                    f"https://api.stripe.com/v1/customers/{cid}",
                    auth=(settings.stripe_secret_key, ""),
                    timeout=10,
                ).raise_for_status()
                out["stripe"] = "deleted"
            except httpx.HTTPError as e:
                out["stripe"] = f"error:{type(e).__name__}"
    if settings.auth_mode == "clerk" and settings.clerk_secret_key:
        try:
            httpx.delete(
                f"https://api.clerk.com/v1/users/{user.clerk_user_id}",
                headers={"Authorization": f"Bearer {settings.clerk_secret_key}"},
                timeout=10,
            ).raise_for_status()
            out["clerk"] = "deleted"
        except httpx.HTTPError as e:
            out["clerk"] = f"error:{type(e).__name__}"
    return out


def purge_user(user_id: uuid.UUID) -> None:
    """Hard delete (cascade). Proof uploads/exports removed from storage. Audit log keeps only IDs."""
    settings = get_settings()
    storage = get_storage()
    with session_scope() as s:
        # Row lock: serializes with build_export, so an export finishing mid-purge is either seen
        # (and its file deleted here) or finds the user gone and writes nothing.
        user = s.get(User, user_id, with_for_update=True)
        if user is None:
            return
        ref = keyed_hash(settings.hmac_key, str(user_id))
        for c in s.scalars(
            select(Claim).where(Claim.user_id == user_id, Claim.paid_proof_s3_key.is_not(None))
        ):
            storage.delete(settings.s3_bucket_uploads, c.paid_proof_s3_key or "")
        for ex in s.scalars(
            select(DataExport).where(DataExport.user_id == user_id, DataExport.storage_key.is_not(None))
        ):
            storage.delete(settings.s3_bucket_exports, ex.storage_key or "")
        customers = [
            x.stripe_customer_id
            for x in s.scalars(select(Subscription).where(Subscription.user_id == user_id))
        ]
        cleanup = _external_cleanup(user, customers)
        req = s.scalars(
            select(DeletionRequest).where(
                DeletionRequest.user_ref == ref, DeletionRequest.completed_at.is_(None)
            )
        ).first()
        if req is None:
            req = DeletionRequest(user_ref=ref)
            s.add(req)
        req.completed_at = datetime.now(UTC)
        req.external_cleanup = cleanup
        # Let Postgres ON DELETE CASCADE remove profile, names, addresses, matches, claims, notifications, ...
        s.execute(text("DELETE FROM users WHERE id = :u"), {"u": user_id})
    log(logger, "account.purged", user_ref=ref[:12])
