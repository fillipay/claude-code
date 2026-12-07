"""Match access decision with the DB lookups it needs. Shared by the API serializers and worker
jobs (exports) so record details are redacted by exactly one policy (§14.3, ADR-0001)."""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.orm import Session

from mb_core import access
from mb_core.db.models import Match, ProfileName, User
from mb_core.reference_data import nickname_equivalents


def viewer_for(u: User) -> access.Viewer:
    return access.Viewer(u.idv_status, u.idv_verified_name, u.plan, u.free_full_claim_used)


def _same_person_name(row_first: str, row_last: str, first: str, last: str) -> bool:
    """The match's name variant must come from THIS verified row: same last name, and the same
    first name or one of its nickname expansions (matching.expand_name_variants)."""
    if row_last != last:
        return False
    return row_first == first or first in nickname_equivalents(row_first)


def access_for(db: Session, u: User, m: Match) -> access.AccessDecision:
    """A "claimed" match (the user reported their claim paid) is only reachable through an
    unlocked claim, so it stays viewable like an active one."""
    ev = m.evidence or {}
    kind = str(ev.get("name_variant", "legal"))
    first, last = str(ev.get("variant_first", "")), str(ev.get("variant_last", ""))
    former_verified = kind == "former" and any(
        _same_person_name(row_first or "", row_last or "", first, last)
        for row_first, row_last in db.execute(
            select(ProfileName.first_norm, ProfileName.last_norm).where(
                ProfileName.profile_id == m.profile_id,
                ProfileName.kind == "former",
                ProfileName.former_verified.is_(True),
            )
        ).all()
    )
    return access.decide(
        viewer_for(u),
        access.MatchAccessInput(
            kind,
            first,
            last,
            former_verified,
            m.unlocked_at is not None,
            "active" if m.status == "claimed" else m.status,
        ),
    )
