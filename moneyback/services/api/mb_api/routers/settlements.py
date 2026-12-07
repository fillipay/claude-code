from __future__ import annotations

from datetime import UTC, date, datetime

from fastapi import APIRouter
from mb_core import eligibility
from mb_core.db.models import Profile, Settlement, SettlementAnswer, User
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from mb_api.deps.auth import DB, CurrentUser
from mb_api.errors import Problem, not_found
from mb_api.schemas import (
    AnswersIn,
    CriterionOut,
    EligibilityOut,
    SettlementDetailOut,
    SettlementFeedOut,
    SettlementOut,
)

router = APIRouter(prefix="/v1", tags=["settlements"])
FREE_VISIBLE = 3


def _open(db: DB) -> list[Settlement]:
    return list(
        db.scalars(
            select(Settlement).where(
                Settlement.status == "published", Settlement.claim_deadline > datetime.now(UTC)
            )
        )
    )


def _out(s: Settlement, reasons: list[str] | None = None, result: str | None = None) -> SettlementOut:
    return SettlementOut(
        slug=s.slug,
        title=s.title,
        defendant=s.defendant,
        administrator=s.administrator,
        official_url=s.official_url,
        claim_url=s.claim_url,
        claim_deadline=s.claim_deadline,
        deadline_tz=s.deadline_tz,
        payout_estimate_text=s.payout_estimate_text,
        proof_required=s.proof_required,
        third_party_policy=s.third_party_policy,
        geography=list(s.geography),
        status=s.status,
        rank_reasons=reasons or [],
        my_result=result,
    )


def rank(
    s: Settlement, states: set[str], entities: list[str]
) -> tuple[tuple[int, int, float, int], list[str]]:
    """§10.3: (a) geography (b) entity overlap (c) deadline proximity (d) payout."""
    reasons: list[str] = []
    geo = 1 if ("US" in s.geography or states & set(s.geography)) else 0
    if geo and "US" not in s.geography:
        reasons.append("Covers a state you lived in")
    names = {s.defendant.upper()} | {
        str(c.get("params", {}).get("company", "")).upper() for c in s.criteria.get("criteria", [])
    }
    overlap = 1 if any(e and any(e in n or n in e for n in names if n) for e in entities) else 0
    if overlap:
        reasons.append("Involves a company you listed")
    days = (s.claim_deadline - datetime.now(UTC)).days if s.claim_deadline else 9999
    return (-geo, -overlap, days, -(s.fund_total_cents or 0)), reasons


def _profile_ctx(db: DB, user: User) -> tuple[set[str], list[str], Profile | None]:
    p = db.scalars(select(Profile).where(Profile.user_id == user.id)).first()
    if p is None:
        return set(), [], None
    return {a.state for a in p.addresses}, [e.name_norm for e in p.entities], p


@router.get("/settlements", response_model=SettlementFeedOut)
def feed(user: CurrentUser, db: DB) -> SettlementFeedOut:
    states, entities, _ = _profile_ctx(db, user)
    ranked = sorted(((*rank(s, states, entities), s) for s in _open(db)), key=lambda t: t[0])
    ranked = [r for r in ranked if r[0][0] == -1]  # geography must match
    answers = {
        a.settlement_id: a.result
        for a in db.scalars(select(SettlementAnswer).where(SettlementAnswer.user_id == user.id))
    }
    visible = ranked if user.plan in ("plus", "family") else ranked[:FREE_VISIBLE]
    return SettlementFeedOut(
        items=[_out(s, why, answers.get(s.id)) for _, why, s in visible],
        hidden_count=len(ranked) - len(visible),
    )


def _get_open(db: DB, slug: str) -> Settlement:
    s = db.scalars(
        select(Settlement).where(Settlement.slug == slug, Settlement.status.in_(["published", "closed"]))
    ).first()
    if s is None:
        raise not_found("Settlement")
    return s


def _prefill(c: dict[str, object], p: Profile | None, states: set[str]) -> str | None:
    """resident_of / age_at_least may be pre-answered but are always shown for confirmation (R12)."""
    params = c.get("params") or {}
    assert isinstance(params, dict)
    if c["type"] == "resident_of" and params.get("states"):
        return "yes" if states & set(params["states"]) else None
    if c["type"] == "age_at_least" and p and p.birth_year and params.get("min_age"):
        age = date.today().year - p.birth_year - 1
        return "yes" if age >= int(params["min_age"]) else None
    return None


@router.get("/settlements/{slug}", response_model=SettlementDetailOut)
def detail(slug: str, user: CurrentUser, db: DB) -> SettlementDetailOut:
    s = _get_open(db, slug)
    states, _, p = _profile_ctx(db, user)
    prev = db.scalars(
        select(SettlementAnswer).where(
            SettlementAnswer.user_id == user.id,
            SettlementAnswer.settlement_id == s.id,
            SettlementAnswer.criteria_version == s.criteria_version,
        )
    ).first()
    base = _out(s, result=prev.result if prev else None).model_dump()
    crit = [
        CriterionOut(
            id=c["id"],
            type=c["type"],
            question=c["question"],
            required=c["required"],
            proof_hint=c.get("proof_hint"),
            prefill=_prefill(c, p, states),
        )
        for c in s.criteria.get("criteria", [])
    ]
    return SettlementDetailOut(
        **base, logic=s.criteria.get("logic", "all"), criteria=crit, criteria_version=s.criteria_version
    )


@router.post("/settlements/{slug}/answers", response_model=EligibilityOut)
def answer(slug: str, body: AnswersIn, user: CurrentUser, db: DB) -> EligibilityOut:
    s = _get_open(db, slug)
    if s.status != "published":
        raise Problem(409, "This settlement is closed")
    ids = {c["id"] for c in s.criteria.get("criteria", [])}
    unknown = set(body.answers) - ids
    if unknown:
        raise Problem(422, "Unknown criteria", ", ".join(sorted(unknown)))
    result = eligibility.evaluate(s.criteria, body.answers, s.proof_required or "none")
    stmt = (
        insert(SettlementAnswer)
        .values(
            user_id=user.id,
            settlement_id=s.id,
            criteria_version=s.criteria_version,
            answers=body.answers,
            result=result,
        )
        .on_conflict_do_update(
            index_elements=["user_id", "settlement_id", "criteria_version"],
            set_={"answers": body.answers, "result": result},
        )
    )
    db.execute(stmt)
    hints = [str(c["proof_hint"]) for c in s.criteria["criteria"] if c.get("proof_hint")]
    return EligibilityOut(
        result=result,
        criteria_version=s.criteria_version,
        claim_url=s.claim_url if result in ("eligible", "likely_proof_needed") else None,
        proof_hints=hints,
    )
