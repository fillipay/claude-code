"""Redaction lives HERE (§14.3), never only in the frontend."""

from __future__ import annotations

import uuid

from mb_core import access
from mb_core.copy_rules import free_claim_disclosure
from mb_core.db.models import Claim, Match, ProfileName, User
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from mb_api.schemas import MatchOut

_SAFE_EVIDENCE_LOCKED = ("explain", "name_variant")
_STATUS_NOTE = {
    "gone": "This record is no longer listed by the state.",
    "claimed": "You reported this claim as paid.",
    "dismissed": "You marked this as not yours.",
}


def viewer_for(u: User) -> access.Viewer:
    return access.Viewer(u.idv_status, u.idv_verified_name, u.plan, u.free_full_claim_used)


def access_for(db: Session, u: User, m: Match) -> access.AccessDecision:
    ev = m.evidence or {}
    kind = str(ev.get("name_variant", "legal"))
    first, last = str(ev.get("variant_first", "")), str(ev.get("variant_last", ""))
    former_verified = False
    if kind == "former":
        former_verified = (
            db.scalars(
                select(ProfileName.id).where(
                    ProfileName.profile_id == m.profile_id,
                    ProfileName.kind == "former",
                    ProfileName.former_verified.is_(True),
                    ProfileName.last_norm == last,
                )
            ).first()
            is not None
        )
    return access.decide(
        viewer_for(u),
        access.MatchAccessInput(kind, first, last, former_verified, m.unlocked_at is not None, m.status),
    )


def serialize(db: Session, u: User, m: Match) -> MatchOut:
    rec = db.execute(
        text(
            "SELECT owner_raw, holder_name, property_type, amount_cents, amount_band, record_url "
            "FROM property_records WHERE source_code = :c AND source_property_id = :p"
        ),
        {"c": m.source_code, "p": m.source_property_id},
    ).first()
    decision = access_for(db, u, m)
    unlocked = decision.unlocked
    ev = m.evidence or {}
    amount_cents = rec.amount_cents if rec else ev.get("amount_cents_seen")
    band = rec.amount_band if rec else None
    claim_id = db.scalars(select(Claim.id).where(Claim.match_id == m.id, Claim.user_id == u.id)).first()
    if unlocked:
        evidence = {
            k: v for k, v in ev.items() if k not in ("variant_first", "variant_last", "amount_cents_seen")
        }
    else:
        evidence = {k: ev[k] for k in _SAFE_EVIDENCE_LOCKED if k in ev}
    return MatchOut(
        id=m.id,
        state=m.record_state,
        tier=m.tier,
        score=float(m.score),
        property_type=rec.property_type if rec else "other",
        value_display=access.value_display(amount_cents, band, exact=unlocked),
        amount_cents=amount_cents if unlocked else None,
        holder_name=rec.holder_name if (unlocked and rec) else None,
        source_property_id=m.source_property_id if unlocked else None,
        record_url=rec.record_url if (unlocked and rec) else None,
        owner_name=rec.owner_raw if (unlocked and rec) else None,
        evidence=evidence,
        locked=not unlocked,
        lock_reason=decision.reason,
        can_unlock_with_free_claim=decision.can_unlock_with_free_claim,
        free_claim_disclosure=True,
        disclosure_text=free_claim_disclosure(m.record_state),
        status=m.status,
        status_note=_STATUS_NOTE.get(m.status),
        user_verdict=m.user_verdict,
        claim_id=claim_id,
    )


def owned_match(db: Session, u: User, match_id: uuid.UUID) -> Match | None:
    from mb_core.db.models import Profile

    return db.scalars(
        select(Match)
        .join(Profile, Profile.id == Match.profile_id)
        .where(Match.id == match_id, Profile.user_id == u.id)
    ).first()
