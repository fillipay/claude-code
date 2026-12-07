from __future__ import annotations

import base64
import uuid
from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, Query
from mb_core import access
from mb_core.db.access import access_for
from mb_core.db.models import Match, Profile, User
from sqlalchemy import select, text, update

from mb_api.deps.auth import DB, CurrentUser
from mb_api.errors import Problem, not_found
from mb_api.schemas import MatchOut, MatchSummary, Page, VerdictIn
from mb_api.serializers.matches import owned_match, serialize
from mb_api.services.audit import audit

router = APIRouter(prefix="/v1", tags=["matches"])


def _enc(score: float, mid: uuid.UUID) -> str:
    return base64.urlsafe_b64encode(f"{score:.3f}|{mid}".encode()).decode()


def _dec(cursor: str) -> tuple[float, uuid.UUID]:
    try:
        s, i = base64.urlsafe_b64decode(cursor.encode()).decode().split("|")
        return float(s), uuid.UUID(i)
    except (ValueError, UnicodeDecodeError) as e:
        raise Problem(400, "Invalid cursor") from e


@router.get("/matches", response_model=Page[MatchOut])
def list_matches(
    user: CurrentUser,
    db: DB,
    state: str | None = Query(default=None, pattern=r"^[A-Z]{2}$"),
    tier: Literal["likely", "possible"] | None = None,
    include_dismissed: bool = False,
    cursor: str | None = None,
    limit: int = Query(default=25, ge=1, le=100),
) -> Page[MatchOut]:
    q = select(Match).join(Profile, Profile.id == Match.profile_id).where(Profile.user_id == user.id)
    if not include_dismissed:
        q = q.where(Match.status != "dismissed")
    if state:
        q = q.where(Match.record_state == state)
    if tier:
        q = q.where(Match.tier == tier)
    if cursor:
        cs, cid = _dec(cursor)
        q = q.where((Match.score < cs) | ((Match.score == cs) & (Match.id > cid)))
    rows = list(db.scalars(q.order_by(Match.score.desc(), Match.id).limit(limit + 1)))
    nxt = _enc(float(rows[limit - 1].score), rows[limit - 1].id) if len(rows) > limit else None
    return Page(items=[serialize(db, user, m) for m in rows[:limit]], next_cursor=nxt)


@router.get("/matches/summary", response_model=MatchSummary)
def summary(user: CurrentUser, db: DB) -> MatchSummary:
    rows = db.execute(
        text(
            "SELECT m.tier, m.record_state, r.amount_cents, r.amount_band FROM matches m "
            "JOIN profiles p ON p.id = m.profile_id "
            "LEFT JOIN property_records r ON r.source_code = m.source_code "
            "AND r.source_property_id = m.source_property_id "
            "WHERE p.user_id = :u AND m.status = 'active'"
        ),
        {"u": user.id},
    ).all()  # BR7: gone excluded
    total = access.at_least_total_cents([(r.amount_cents, r.amount_band) for r in rows])
    return MatchSummary(
        total=len(rows),
        likely=sum(1 for r in rows if r.tier == "likely"),
        possible=sum(1 for r in rows if r.tier == "possible"),
        at_least_cents=total,
        # Round DOWN: "at least" must never overstate ($9.60 is "At least $9", not $10).
        at_least_display=f"At least ${total // 100:,} found" if total else "No amounts listed yet",
        states=sorted({r.record_state for r in rows}),
    )


@router.get("/matches/{match_id}", response_model=MatchOut)
def get_match(match_id: uuid.UUID, user: CurrentUser, db: DB) -> MatchOut:
    m = owned_match(db, user, match_id)
    if m is None:
        raise not_found("Match")
    out = serialize(db, user, m)
    if not out.locked:
        audit(db, user.id, user.role, "match.view_full", "match", str(m.id))
    return out


@router.post("/matches/{match_id}/verdict", response_model=MatchOut)
def set_verdict(match_id: uuid.UUID, body: VerdictIn, user: CurrentUser, db: DB) -> MatchOut:
    m = owned_match(db, user, match_id)
    if m is None:
        raise not_found("Match")
    m.user_verdict, m.verdict_at = body.verdict, datetime.now(UTC)
    if body.verdict == "not_mine" and m.status == "active":
        m.status = "dismissed"  # BR9 tombstone
    elif body.verdict != "not_mine" and m.status == "dismissed":
        m.status = "active"
    return serialize(db, user, m)


@router.post("/matches/{match_id}/unlock", response_model=MatchOut)
def unlock(match_id: uuid.UUID, user: CurrentUser, db: DB) -> MatchOut:
    """BR2: consumes the one free full claim. Atomic so double-clicks can't spend it twice."""
    m = owned_match(db, user, match_id)
    if m is None:
        raise not_found("Match")
    d = access_for(db, user, m)
    if d.unlocked:
        return serialize(db, user, m)
    if not d.can_unlock_with_free_claim:
        raise Problem(403, "Cannot unlock this match", d.reason, lock_reason=d.reason)
    res = db.execute(
        update(User)
        .where(User.id == user.id, User.free_full_claim_used.is_(False))
        .values(free_full_claim_used=True)
        .returning(User.id)
    )
    if res.scalar_one_or_none() is None:
        raise Problem(409, "Free full claim already used")
    m.unlocked_at = datetime.now(UTC)
    audit(db, user.id, user.role, "match.unlock_free_claim", "match", str(m.id))
    db.flush()
    db.refresh(user)
    return serialize(db, user, m)
