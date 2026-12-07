"""Admin console API (§14.4, §15). Every route needs a staff role AND MFA; actions are audited."""

from __future__ import annotations

import re
import tempfile
import uuid
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any, Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from fastapi import APIRouter, File, Query, UploadFile
from mb_core import eligibility
from mb_core.copy_rules import find_banned
from mb_core.db.models import (
    Claim,
    DataSource,
    FeatureFlag,
    IngestionRun,
    Match,
    Profile,
    ProfileName,
    Settlement,
    StateRule,
    User,
)
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import func, select, text

from mb_api.deps.auth import DB, require_role
from mb_api.deps.ratelimit import hit
from mb_api.errors import Problem, not_found
from mb_api.services.audit import audit

router = APIRouter(prefix="/v1/admin", tags=["admin"])
OPS = require_role("ops", "admin")
SUPPORT = require_role("support", "ops", "admin")
ADMIN = require_role("admin")


def _mask(v: str | None) -> str | None:
    if not v:
        return v
    if "@" in v:
        local, _, dom = v.partition("@")
        return f"{local[:1]}***@{dom}"
    return re.sub(r"(?<=\w)\w", "*", v)


class SourceOut(BaseModel):
    code: str
    state: str | None
    kind: str
    method: str
    status: str
    name: str | None
    legal_basis: str | None
    legal_approved: bool
    terms_checked_at: date | None
    cadence_cron: str | None
    last_run_status: str | None = None


@router.get("/sources", response_model=list[SourceOut])
def sources(db: DB, staff: User = OPS) -> list[SourceOut]:
    out = []
    for s in db.scalars(select(DataSource).order_by(DataSource.kind, DataSource.code)):
        last = db.scalars(
            select(IngestionRun.status)
            .where(IngestionRun.source_code == s.code)
            .order_by(IngestionRun.started_at.desc())
            .limit(1)
        ).first()
        out.append(
            SourceOut.model_validate(s, from_attributes=True).model_copy(update={"last_run_status": last})
        )
    return out


class SourcePatch(BaseModel):
    status: Literal["planned", "requested", "active", "paused", "deeplink_only"] | None = None
    cadence_cron: str | None = None


@router.patch("/sources/{code}", response_model=SourceOut)
def patch_source(code: str, body: SourcePatch, db: DB, staff: User = OPS) -> SourceOut:
    s = db.get(DataSource, code)
    if s is None:
        raise not_found("Source")
    if body.status == "active" and not (s.legal_approved and s.legal_basis):
        raise Problem(409, "Cannot activate a source without legal approval (R5)")
    if body.status:
        s.status = body.status
    if body.cadence_cron is not None:
        s.cadence_cron = body.cadence_cron
    audit(db, staff.id, staff.role, "source.update", "data_source", code, body.model_dump(exclude_none=True))
    return SourceOut.model_validate(s, from_attributes=True)


class RunOut(BaseModel):
    id: uuid.UUID
    source_code: str
    status: str
    rows_total: int | None
    rows_loaded: int | None
    rows_rejected: int | None
    value_total_cents: int | None
    validation_report: dict[str, Any] | None
    started_at: datetime
    finished_at: datetime | None


@router.get("/runs", response_model=list[RunOut])
def runs(
    db: DB, staff: User = OPS, source: str | None = None, limit: int = Query(50, le=100)
) -> list[RunOut]:
    q = select(IngestionRun).order_by(IngestionRun.started_at.desc()).limit(limit)
    if source:
        q = q.where(IngestionRun.source_code == source)
    return [RunOut.model_validate(r, from_attributes=True) for r in db.scalars(q)]


class ReasonIn(BaseModel):
    reason: str = Field(min_length=5, max_length=300)


@router.post("/runs/{run_id}/approve", response_model=RunOut)
def approve(run_id: uuid.UUID, body: ReasonIn, db: DB, staff: User = OPS) -> RunOut:
    from mb_workers.ingestion.pipeline import approve_run
    from mb_workers.tasks import rematch_source

    audit(db, staff.id, staff.role, "run.approve", "ingestion_run", str(run_id), {"reason": body.reason})
    db.commit()
    try:
        approve_run(run_id, staff.id)
    except RuntimeError as e:
        raise Problem(409, str(e)) from e
    r = db.get(IngestionRun, run_id)
    db.refresh(r)
    assert r is not None
    rematch_source.delay(r.source_code, str(r.id))
    return RunOut.model_validate(r, from_attributes=True)


@router.post("/runs/{run_id}/rollback", response_model=RunOut)
def rollback(run_id: uuid.UUID, body: ReasonIn, db: DB, staff: User = OPS) -> RunOut:
    from mb_workers.ingestion.pipeline import rollback_run

    audit(db, staff.id, staff.role, "run.rollback", "ingestion_run", str(run_id), {"reason": body.reason})
    db.commit()
    try:
        rollback_run(run_id)
    except RuntimeError as e:
        raise Problem(409, str(e)) from e
    r = db.get(IngestionRun, run_id)
    db.refresh(r)
    return RunOut.model_validate(r, from_attributes=True)


@router.post("/sources/{code}/upload", status_code=202)
async def upload(code: str, db: DB, file: UploadFile = File(...), staff: User = OPS) -> dict[str, str]:
    """Manual upload (TX, NY fallback). Stand-in for the presigned S3 upload."""
    from mb_workers.ingestion.pipeline import SourceNotApproved, assert_source_ingestible
    from mb_workers.tasks import ingest_source_file

    try:
        assert_source_ingestible(db.get(DataSource, code), code)
    except SourceNotApproved as e:
        raise Problem(409, str(e)) from e
    suffix = Path(file.filename or "upload.csv").suffix or ".csv"
    tmp = Path(tempfile.mkdtemp(prefix="mb-upload-")) / f"{code}{suffix}"
    tmp.write_bytes(await file.read())
    audit(db, staff.id, staff.role, "source.manual_upload", "data_source", code)
    db.commit()
    res = ingest_source_file.delay(code, str(tmp))
    return {"task_id": str(res.id)}


# ---- Settlements ----------------------------------------------------------------


class SettlementIn(BaseModel):
    slug: str = Field(pattern=r"^[a-z0-9-]{3,80}$")
    title: str = Field(max_length=200)
    defendant: str = Field(max_length=200)
    court: str | None = None
    case_number: str | None = None
    administrator: str | None = None
    official_url: str | None = Field(default=None, pattern=r"^https://")
    claim_url: str | None = Field(default=None, pattern=r"^https://")
    claim_deadline: datetime | None = None
    deadline_tz: str | None = "America/New_York"
    fund_total_cents: int | None = Field(default=None, ge=0)
    payout_estimate_text: str | None = Field(default=None, max_length=300)
    proof_required: Literal["none", "optional", "required"] | None = None
    third_party_policy: Literal["user_must_file", "tpf_allowed", "unknown"] = "unknown"
    geography: list[str] = ["US"]
    criteria: dict[str, Any] = {"logic": "all", "criteria": []}
    source_text: str | None = None

    @model_validator(mode="after")
    def _deadline_in_its_timezone(self) -> SettlementIn:
        """A deadline typed without an offset means wall-clock time in deadline_tz, not UTC."""
        if self.deadline_tz is not None:
            try:
                tz = ZoneInfo(self.deadline_tz)
            except (ZoneInfoNotFoundError, ValueError) as e:
                raise ValueError(f"unknown timezone {self.deadline_tz!r}") from e
        if self.claim_deadline is not None and self.claim_deadline.tzinfo is None:
            if self.deadline_tz is None:
                raise ValueError("claim_deadline without an offset needs deadline_tz")
            self.claim_deadline = self.claim_deadline.replace(tzinfo=tz)
        return self


class AdminSettlementOut(SettlementIn):
    id: uuid.UUID
    status: str
    criteria_version: int
    extracted_by: str | None
    created_by: uuid.UUID | None
    reviewed_by: uuid.UUID | None


def _validate_settlement(body: SettlementIn) -> None:
    errs = eligibility.validate_criteria(body.criteria) if body.criteria.get("criteria") else []
    texts = [body.title, body.payout_estimate_text or ""] + [
        c.get("question", "") for c in body.criteria.get("criteria", [])
    ]
    banned = sorted({b for t in texts for b in find_banned(t)})
    if banned:
        errs.append(f"banned phrases: {', '.join(banned)}")
    if errs:
        raise Problem(422, "Invalid settlement", "; ".join(errs))


@router.get("/settlements", response_model=list[AdminSettlementOut])
def list_settlements(db: DB, staff: User = OPS, status: str | None = None) -> list[AdminSettlementOut]:
    q = select(Settlement).order_by(Settlement.updated_at.desc())
    if status:
        q = q.where(Settlement.status == status)
    return [AdminSettlementOut.model_validate(s, from_attributes=True) for s in db.scalars(q)]


@router.post("/settlements", response_model=AdminSettlementOut, status_code=201)
def create_settlement(body: SettlementIn, db: DB, staff: User = OPS) -> AdminSettlementOut:
    _validate_settlement(body)
    if db.scalars(select(Settlement).where(Settlement.slug == body.slug)).first():
        raise Problem(409, "Slug already exists")
    s = Settlement(**body.model_dump(), status="draft", extracted_by="human", created_by=staff.id)
    db.add(s)
    db.flush()
    audit(db, staff.id, staff.role, "settlement.create", "settlement", str(s.id))
    return AdminSettlementOut.model_validate(s, from_attributes=True)


@router.put("/settlements/{sid}", response_model=AdminSettlementOut)
def update_settlement(sid: uuid.UUID, body: SettlementIn, db: DB, staff: User = OPS) -> AdminSettlementOut:
    s = db.get(Settlement, sid)
    if s is None:
        raise not_found("Settlement")
    _validate_settlement(body)
    criteria_changed = body.criteria != s.criteria
    for k, v in body.model_dump().items():
        setattr(s, k, v)
    if s.status == "published":
        s.status = "in_review"  # edits to live data go back through review
    if criteria_changed:
        s.criteria_version += 1
    audit(db, staff.id, staff.role, "settlement.update", "settlement", str(s.id))
    return AdminSettlementOut.model_validate(s, from_attributes=True)


@router.post("/settlements/{sid}/publish", response_model=AdminSettlementOut)
def publish(sid: uuid.UUID, db: DB, staff: User = OPS) -> AdminSettlementOut:
    """ADR-6: no LLM draft reaches users without review; four-eyes for LLM drafts."""
    s = db.get(Settlement, sid)
    if s is None:
        raise not_found("Settlement")
    if s.status not in ("draft", "in_review"):
        raise Problem(409, f"Cannot publish from {s.status}")
    if s.extracted_by == "llm" and s.created_by == staff.id:
        raise Problem(403, "LLM drafts need a reviewer other than the creator (four-eyes)")
    missing = [
        f
        for f in ("official_url", "claim_url", "claim_deadline", "deadline_tz", "proof_required")
        if getattr(s, f) is None
    ]
    if missing or not s.criteria.get("criteria"):
        raise Problem(422, "Settlement incomplete", ", ".join(missing or ["criteria"]))
    errs = eligibility.validate_criteria(s.criteria)
    if errs:
        raise Problem(422, "Invalid criteria", "; ".join(errs))
    if s.claim_deadline is not None and s.claim_deadline < datetime.now(UTC):
        raise Problem(422, "Deadline already passed")
    s.status, s.reviewed_by, s.reviewed_at = "published", staff.id, datetime.now(UTC)
    audit(db, staff.id, staff.role, "settlement.publish", "settlement", str(s.id))
    return AdminSettlementOut.model_validate(s, from_attributes=True)


@router.post("/settlements/{sid}/withdraw", response_model=AdminSettlementOut)
def withdraw(sid: uuid.UUID, body: ReasonIn, db: DB, staff: User = OPS) -> AdminSettlementOut:
    s = db.get(Settlement, sid)
    if s is None:
        raise not_found("Settlement")
    s.status = "withdrawn"
    audit(db, staff.id, staff.role, "settlement.withdraw", "settlement", str(s.id), {"reason": body.reason})
    return AdminSettlementOut.model_validate(s, from_attributes=True)


@router.post("/settlements/{sid}/extract", status_code=202)
def extract(sid: uuid.UUID, db: DB, staff: User = OPS) -> dict[str, str]:
    from mb_workers.tasks import extract_settlement

    if db.get(Settlement, sid) is None:
        raise not_found("Settlement")
    flag = db.get(FeatureFlag, "llm_extraction")
    if not (flag and flag.enabled):
        raise Problem(409, "LLM extraction is disabled (feature flag llm_extraction)")
    audit(db, staff.id, staff.role, "settlement.extract", "settlement", str(sid))
    db.commit()
    return {"task_id": str(extract_settlement.delay(str(sid)).id)}


# ---- State rules -------------------------------------------------------------------


class StateRuleIn(BaseModel):
    name: str | None = None
    claim_online: bool = False
    claim_portal_url: str | None = None
    search_url: str | None = None
    typical_processing_days: int | None = Field(default=None, ge=0, le=3650)
    documents_required: list[str] = []
    success_fee_allowed: bool = False
    fee_cap_pct: float | None = Field(default=None, ge=0, le=100)
    finder_registration_required: bool | None = None
    finder_wait_period_days: int | None = None
    legal_review_ref: str | None = None
    notes: str | None = None


@router.put("/state-rules/{state}")
def put_state_rule(state: str, body: StateRuleIn, db: DB, staff: User = OPS) -> dict[str, str]:
    st = state.upper()
    if not re.fullmatch(r"[A-Z]{2}", st):
        raise Problem(422, "Invalid state")
    r = db.get(StateRule, st) or StateRule(state=st)
    if body.success_fee_allowed != r.success_fee_allowed:
        if staff.role != "admin":
            raise Problem(403, "Only admins may change success_fee_allowed")
        if body.success_fee_allowed and not body.legal_review_ref:
            raise Problem(422, "legal_review_ref required to allow success fees (R3)")
    for k, v in body.model_dump().items():
        setattr(r, k, v)
    if body.legal_review_ref:
        r.legal_reviewed_at = date.today()
    db.add(r)
    audit(
        db,
        staff.id,
        staff.role,
        "state_rules.update",
        "state",
        st,
        {"success_fee_allowed": body.success_fee_allowed},
    )
    return {"status": "saved"}


# ---- Support -------------------------------------------------------------------------


@router.get("/support/users")
def lookup(email: str, db: DB, staff: User = SUPPORT) -> list[dict[str, Any]]:
    hit(f"admin-lookup:{staff.id}", 100, 3600)
    users = list(db.scalars(select(User).where(User.email == email.lower())))
    for u in users:
        audit(db, staff.id, staff.role, "admin.view_user", "user", str(u.id))
    return [
        {
            "id": str(u.id),
            "email": _mask(u.email),
            "plan": u.plan,
            "idv_status": u.idv_status,
            "created_at": u.created_at.isoformat(),
        }
        for u in users
    ]


@router.get("/support/users/{user_id}")
def view_user(user_id: uuid.UUID, db: DB, staff: User = SUPPORT, reveal: bool = False) -> dict[str, Any]:
    u = db.get(User, user_id)
    if u is None:
        raise not_found("User")
    audit(db, staff.id, staff.role, "admin.reveal_user" if reveal else "admin.view_user", "user", str(u.id))
    m = (lambda v: v) if reveal else _mask
    p = db.scalars(select(Profile).where(Profile.user_id == u.id)).first()
    names = [
        {
            "id": str(n.id),
            "kind": n.kind,
            "first": m(n.first_name),
            "last": m(n.last_name),
            "former_verified": n.former_verified,
        }
        for n in (p.names if p else [])
    ]
    matches = db.execute(
        select(Match.tier, Match.status, Match.record_state)
        .join(Profile, Profile.id == Match.profile_id)
        .where(Profile.user_id == u.id)
    ).all()
    claims = db.execute(select(Claim.kind, Claim.status).where(Claim.user_id == u.id)).all()
    return {
        "id": str(u.id),
        "email": m(u.email),
        "plan": u.plan,
        "idv_status": u.idv_status,
        "idv_verified_name": m(u.idv_verified_name),
        "names": names,
        "matches": [dict(r._mapping) for r in matches],
        "claims": [dict(r._mapping) for r in claims],
    }


@router.post("/support/names/{name_id}/verify-former")
def verify_former(name_id: uuid.UUID, body: ReasonIn, db: DB, staff: User = SUPPORT) -> dict[str, str]:
    """ADR-0001: support verifies a former name (e.g. marriage certificate seen) before it can unlock."""
    n = db.get(ProfileName, name_id)
    if n is None or n.kind != "former":
        raise not_found("Former name")
    n.former_verified = True
    audit(
        db,
        staff.id,
        staff.role,
        "support.verify_former_name",
        "profile_name",
        str(n.id),
        {"reason": body.reason},
    )
    return {"status": "verified"}


@router.post("/support/users/{user_id}/rescan", status_code=202)
def rescan(user_id: uuid.UUID, db: DB, staff: User = SUPPORT) -> dict[str, str]:
    from mb_workers.tasks import enqueue_scan

    p = db.scalars(select(Profile).where(Profile.user_id == user_id)).first()
    if p is None:
        raise not_found("User")
    audit(db, staff.id, staff.role, "support.rescan", "user", str(user_id))
    db.commit()
    return {"scan_id": enqueue_scan(p.id, "scheduled")}


# ---- Match quality, flags ----------------------------------------------------------------


@router.get("/match-quality")
def match_quality(db: DB, staff: User = OPS) -> dict[str, Any]:
    rows = db.execute(
        text(
            "SELECT tier, record_state, count(*) FILTER (WHERE user_verdict='mine') AS mine, "
            "count(*) FILTER (WHERE user_verdict='not_mine') AS not_mine, count(*) AS total "
            "FROM matches GROUP BY tier, record_state ORDER BY tier, record_state"
        )
    ).all()
    out = []
    for r in rows:
        judged = r.mine + r.not_mine
        out.append(
            {
                "tier": r.tier,
                "state": r.record_state,
                "total": r.total,
                "mine": r.mine,
                "not_mine": r.not_mine,
                "precision": round(r.mine / judged, 3) if judged else None,
            }
        )
    capped = db.scalar(
        select(func.count())
        .select_from(text("scan_jobs"))
        .where(text("(stats->>'common_name_capped')::boolean IS TRUE"))
    )
    return {"by_tier_state": out, "common_name_capped_scans": capped or 0}


class FlagIn(BaseModel):
    enabled: bool


@router.get("/flags")
def flags(db: DB, staff: User = ADMIN) -> list[dict[str, Any]]:
    return [
        {"key": f.key, "enabled": f.enabled, "description": f.description}
        for f in db.scalars(select(FeatureFlag))
    ]


@router.put("/flags/{key}")
def set_flag(key: str, body: FlagIn, db: DB, staff: User = ADMIN) -> dict[str, Any]:
    f = db.get(FeatureFlag, key)
    if f is None:
        raise not_found("Flag")
    if key == "success_fee" and body.enabled:
        approved = db.scalar(
            select(func.count()).select_from(StateRule).where(StateRule.success_fee_allowed.is_(True))
        )
        if not approved:
            raise Problem(409, "No state has counsel-approved success fees (BR8)")
    f.enabled, f.updated_by = body.enabled, staff.id
    audit(db, staff.id, staff.role, "flag.set", "feature_flag", key, {"enabled": body.enabled})
    return {"key": key, "enabled": body.enabled}
