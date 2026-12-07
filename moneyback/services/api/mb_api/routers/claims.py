from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, Header, Query, Request
from mb_core.config import get_settings
from mb_core.copy_rules import free_claim_disclosure
from mb_core.crypto import keyed_hash
from mb_core.db.access import access_for
from mb_core.db.models import Claim, Match, Settlement, StateRule, User
from mb_core.storage import get_storage
from mb_workers.tasks import transition_claim
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from mb_api.deps.auth import DB, CurrentUser
from mb_api.errors import Problem, not_found
from mb_api.schemas import ChecklistIn, ClaimCreate, ClaimEventOut, ClaimOut, Page, TransitionIn, UrlOut
from mb_api.serializers.matches import owned_match
from mb_api.services.audit import audit

router = APIRouter(prefix="/v1", tags=["claims"])
DOC_LABELS = {
    "photo_id": "A government-issued photo ID",
    "proof_of_address_at_time": (
        "Proof you lived at the address on the record (e.g. an old bill or statement)"
    ),
    "proof_of_ssn": "Proof of your Social Security number — you enter this only on the state's own site",
    "account_statement": "An old statement from the company that reported the property",
}
MAX_PROOF = 5 * 1024 * 1024
MAGIC = {b"%PDF": "application/pdf", b"\x89PNG": "image/png", b"\xff\xd8\xff": "image/jpeg"}


def _owned(db: DB, user: User, claim_id: uuid.UUID) -> Claim:
    c = db.scalars(select(Claim).where(Claim.id == claim_id, Claim.user_id == user.id)).first()
    if c is None:
        raise not_found("Claim")
    return c


def _out(db: DB, user: User, c: Claim) -> ClaimOut:
    title, url, copy_fields, slug, disclosure = "Claim", None, [], None, None
    if c.kind == "property" and c.match_id:
        m = db.get(Match, c.match_id)
        rule = db.get(StateRule, c.state) if c.state else None
        rec = (
            db.execute(
                text(
                    "SELECT owner_raw, holder_name, source_property_id, amount_cents, record_url "
                    "FROM property_records WHERE source_code = :c AND source_property_id = :p"
                ),
                {"c": m.source_code, "p": m.source_property_id},
            ).first()
            if m
            else None
        )
        # Same redaction policy as the match itself (§14.3): a lapsed plan, a gone record or a
        # non-verified name must not leak record details through the claim view.
        unlocked = m is not None and access_for(db, user, m).unlocked
        title = f"Unclaimed property in {c.state}"
        url = (rec.record_url if unlocked and rec and rec.record_url else None) or (
            rule.claim_portal_url if rule else None
        )
        disclosure = free_claim_disclosure(c.state or "")
        if rec and unlocked:
            copy_fields = [
                {"label": "Property ID", "value": rec.source_property_id},
                {"label": "Name on record", "value": rec.owner_raw},
                {"label": "Reported by", "value": rec.holder_name or ""},
            ]
            if rec.amount_cents is not None:
                copy_fields.append({"label": "Amount listed", "value": f"${rec.amount_cents / 100:,.2f}"})
    elif c.settlement_id:
        s = db.get(Settlement, c.settlement_id)
        if s:
            title, url, slug = s.title, s.claim_url, s.slug
    actions = {
        "started": ["Gather the documents in the checklist", "Or file now on the official site"],
        "preparing": ["Finish the checklist", "Open the official site when ready"],
        "ready": ["File on the official site", "Come back and tap 'I submitted it'"],
        "submitted_by_user": ["Add your claim number", "Tell us if they ask for more info, approve, or pay"],
        "info_requested": ["Send what they asked for on the official site", "Then tap 'I resubmitted'"],
        "approved": ["Tell us when the payment arrives"],
        "expired": ["If you filed before the deadline, tap 'I submitted it'"],
        "abandoned": ["Restart this claim any time"],
    }.get(c.status, [])
    return ClaimOut(
        id=c.id,
        kind=c.kind,
        status=c.status,
        state=c.state,
        title=title,
        official_url=url,
        checklist=[
            {"item": k, "label": DOC_LABELS.get(k, k.replace("_", " ")), "done": bool(v)}
            for k, v in (c.checklist or {}).items()
        ],
        external_claim_ref=c.external_claim_ref,
        amount_expected_cents=c.amount_expected_cents,
        amount_paid_cents=c.amount_paid_cents,
        copy_fields=copy_fields,
        next_actions=actions,
        events=[ClaimEventOut.model_validate(e, from_attributes=True) for e in c.events],
        disclosure_text=disclosure,
        match_id=c.match_id,
        settlement_slug=slug,
        created_at=c.created_at,
    )


@router.get("/claims", response_model=Page[ClaimOut])
def list_claims(
    user: CurrentUser, db: DB, limit: int = Query(default=50, ge=1, le=100), cursor: str | None = None
) -> Page[ClaimOut]:
    q = select(Claim).where(Claim.user_id == user.id)
    if cursor:
        try:
            q = q.where(Claim.created_at < datetime.fromisoformat(cursor))
        except ValueError as e:
            raise Problem(400, "Invalid cursor") from e
    rows = list(db.scalars(q.order_by(Claim.created_at.desc()).limit(limit + 1)))
    nxt = rows[limit - 1].created_at.isoformat() if len(rows) > limit else None
    return Page(items=[_out(db, user, c) for c in rows[:limit]], next_cursor=nxt)


def _count_recovered(db: DB, c: Claim, paid_cents: int | None) -> None:
    """Public "recovered" metric (R15) counts only what the state record can vouch for: property
    claims, capped at the listed amount. Settlement payouts are unverifiable, so they are tracked
    on the claim but not published. Atomic upsert, so concurrent payments cannot lose updates."""
    if not paid_cents or c.kind != "property" or not c.amount_expected_cents:
        return
    db.execute(
        text(
            "INSERT INTO metrics_public (key, value, as_of) VALUES (:k, :v, CURRENT_DATE) "
            "ON CONFLICT (key) DO UPDATE SET value = metrics_public.value + EXCLUDED.value, "
            "as_of = CURRENT_DATE"
        ),
        {"k": "user_reported_recovered_cents", "v": min(paid_cents, c.amount_expected_cents)},
    )


@router.post("/claims", response_model=ClaimOut, status_code=201)
def create_claim(body: ClaimCreate, user: CurrentUser, db: DB) -> ClaimOut:
    if body.kind == "property":
        assert body.match_id is not None
        m = owned_match(db, user, body.match_id)
        if m is None:
            raise not_found("Match")
        existing = db.scalars(select(Claim).where(Claim.user_id == user.id, Claim.match_id == m.id)).first()
        if existing:
            return _out(db, user, existing)
        if not access_for(db, user, m).unlocked:
            raise Problem(403, "Unlock this match before starting a guided claim")
        # Starting a claim while entitled keeps that one record unlocked, so a lapsed plan does not
        # take details away from someone mid-claim. Other matches follow the plan as usual.
        m.unlocked_at = m.unlocked_at or datetime.now(UTC)
        rule = db.get(StateRule, m.record_state)
        c = Claim(
            user_id=user.id,
            kind="property",
            match_id=m.id,
            state=m.record_state,
            status="started",
            checklist={d: False for d in (rule.documents_required if rule else [])},
            amount_expected_cents=(m.evidence or {}).get("amount_cents_seen"),
        )
    else:
        s = db.scalars(
            select(Settlement).where(
                Settlement.slug == body.settlement_slug, Settlement.status == "published"
            )
        ).first()
        if s is None:
            raise not_found("Settlement")
        existing = db.scalars(
            select(Claim).where(Claim.user_id == user.id, Claim.settlement_id == s.id)
        ).first()
        if existing:
            return _out(db, user, existing)
        c = Claim(
            user_id=user.id,
            kind="settlement",
            settlement_id=s.id,
            status="started",
            checklist={"proof": False} if s.proof_required == "required" else {},
        )
    try:
        with db.begin_nested():
            db.add(c)
            db.flush()
    except IntegrityError:
        # Concurrent duplicate (claims_one_open_per_* unique indexes): return the winner.
        winner = db.scalars(
            select(Claim).where(
                Claim.user_id == user.id,
                Claim.match_id == c.match_id if c.match_id else Claim.settlement_id == c.settlement_id,
            )
        ).first()
        if winner is None:
            raise
        return _out(db, user, winner)
    from mb_core.claims import next_reminder

    c.next_reminder_at = next_reminder("started", datetime.now(UTC), 0, kind=c.kind)  # type: ignore[arg-type]
    from mb_core.db.models import ClaimEvent

    db.add(
        ClaimEvent(claim_id=c.id, from_status=None, to_status="started", actor="user", actor_user_id=user.id)
    )
    db.flush()
    db.refresh(c)
    return _out(db, user, c)


@router.get("/claims/{claim_id}", response_model=ClaimOut)
def get_claim(claim_id: uuid.UUID, user: CurrentUser, db: DB) -> ClaimOut:
    return _out(db, user, _owned(db, user, claim_id))


@router.post("/claims/{claim_id}/checklist", response_model=ClaimOut)
def update_checklist(claim_id: uuid.UUID, body: ChecklistIn, user: CurrentUser, db: DB) -> ClaimOut:
    c = _owned(db, user, claim_id)
    if body.item not in (c.checklist or {}):
        raise Problem(422, "Unknown checklist item")
    c.checklist = {**c.checklist, body.item: body.done}
    if c.status == "started":
        transition_claim(db, c, "preparing", "user", user.id)
    if c.status == "preparing" and all(c.checklist.values()):
        transition_claim(db, c, "ready", "system", None, "checklist complete")
    db.flush()
    db.refresh(c)
    return _out(db, user, c)


@router.post("/claims/{claim_id}/transition", response_model=ClaimOut)
def transition(claim_id: uuid.UUID, body: TransitionIn, user: CurrentUser, db: DB) -> ClaimOut:
    """The ONLY way `submitted_by_user` is ever set: an authenticated user action (R1)."""
    c = _owned(db, user, claim_id)
    transition_claim(db, c, body.to_status, "user", user.id, body.note)
    if body.external_claim_ref:
        c.external_claim_ref = body.external_claim_ref
    if body.to_status == "paid":
        c.amount_paid_cents = body.amount_paid_cents
        if c.match_id:
            m = db.get(Match, c.match_id)
            if m:
                m.status = "claimed"
        _count_recovered(db, c, body.amount_paid_cents)
    audit(db, user.id, user.role, "claim.transition", "claim", str(c.id), {"to": body.to_status})
    db.flush()
    db.refresh(c)
    return _out(db, user, c)


def _upload_token(claim_id: uuid.UUID, user_id: uuid.UUID, exp: int) -> str:
    return keyed_hash(get_settings().hmac_key, f"proof:{claim_id}:{user_id}:{exp}")


@router.post("/claims/{claim_id}/proof-upload-url", response_model=UrlOut)
def proof_upload_url(claim_id: uuid.UUID, user: CurrentUser, db: DB) -> UrlOut:
    c = _owned(db, user, claim_id)
    if c.status not in ("paid", "approved", "submitted_by_user"):
        raise Problem(409, "Proof can be added after you submit the claim")
    exp = int((datetime.now(UTC) + timedelta(minutes=10)).timestamp())
    tok = _upload_token(c.id, user.id, exp)
    return UrlOut(url=f"{get_settings().api_base_url}/v1/claims/{c.id}/proof?exp={exp}&sig={tok}")


@router.put("/claims/{claim_id}/proof", response_model=ClaimOut)
async def upload_proof(
    claim_id: uuid.UUID,
    request: Request,
    user: CurrentUser,
    db: DB,
    exp: int = Query(),
    sig: str = Query(max_length=100),
    content_length: int = Header(default=0),
) -> ClaimOut:
    """Local stand-in for the S3 presigned PUT: size/type conditions enforced server-side."""
    import hmac as _h

    c = _owned(db, user, claim_id)
    if exp < int(datetime.now(UTC).timestamp()) or not _h.compare_digest(
        sig, _upload_token(c.id, user.id, exp)
    ):
        raise Problem(403, "Upload link expired or invalid")
    if content_length > MAX_PROOF:
        raise Problem(413, "File too large (5 MB max)")
    data = await request.body()
    if len(data) > MAX_PROOF:
        raise Problem(413, "File too large (5 MB max)")
    if not any(data.startswith(m) for m in MAGIC):
        raise Problem(415, "Only PDF, JPG or PNG files")
    key = f"proofs/{user.id}/{c.id}/{uuid.uuid4()}"
    get_storage().put(get_settings().s3_bucket_uploads, key, data)
    c.paid_proof_s3_key = key
    db.flush()
    db.refresh(c)
    return _out(db, user, c)
