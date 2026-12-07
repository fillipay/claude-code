from __future__ import annotations

import uuid

from fastapi import APIRouter, Header
from mb_core.config import get_settings
from mb_core.db.models import Profile, ScanJob
from mb_core.matching import MATCHER_VERSION
from sqlalchemy import select

from mb_api.deps.auth import DB, CurrentUser
from mb_api.deps.ratelimit import hit
from mb_api.errors import Problem, not_found
from mb_api.schemas import ScanOut
from mb_api.services import profile as ps
from mb_api.services.turnstile import verify_turnstile

router = APIRouter(prefix="/v1", tags=["scans"])


def _out(j: ScanJob) -> ScanOut:
    return ScanOut(
        id=j.id,
        status=j.status,
        trigger=j.trigger,
        matcher_version=j.matcher_version,
        created_at=j.created_at,
        finished_at=j.finished_at,
        summary={
            k: j.stats[k]
            for k in ("likely", "possible", "new_count", "states", "common_name_capped")
            if j.stats and k in j.stats
        }
        if j.stats
        else None,
    )


@router.post("/scans", response_model=ScanOut, status_code=202)
def start_scan(
    user: CurrentUser,
    db: DB,
    cf_turnstile_response: str | None = Header(default=None, alias="cf-turnstile-response"),
) -> ScanOut:
    verify_turnstile(cf_turnstile_response)
    hit(f"scan:{user.id}", get_settings().scan_rate_per_hour, 3600)
    p = db.scalars(select(Profile).where(Profile.user_id == user.id)).first()
    if p is None or not ps.is_complete(p):
        raise Problem(409, "Profile incomplete", "Add your legal name and at least one address first.")
    job = ScanJob(profile_id=p.id, trigger="user", status="queued", matcher_version=MATCHER_VERSION)
    db.add(job)
    db.commit()
    from mb_workers.tasks import run_scan

    run_scan.delay(str(job.id))
    db.refresh(job)
    return _out(job)


@router.get("/scans/latest", response_model=ScanOut | None)
def latest_scan(user: CurrentUser, db: DB) -> ScanOut | None:
    j = db.scalars(
        select(ScanJob)
        .join(Profile, Profile.id == ScanJob.profile_id)
        .where(Profile.user_id == user.id)
        .order_by(ScanJob.created_at.desc())
        .limit(1)
    ).first()
    return _out(j) if j else None


@router.get("/scans/{scan_id}", response_model=ScanOut)
def get_scan(scan_id: uuid.UUID, user: CurrentUser, db: DB) -> ScanOut:
    j = db.scalars(
        select(ScanJob)
        .join(Profile, Profile.id == ScanJob.profile_id)
        .where(ScanJob.id == scan_id, Profile.user_id == user.id)
    ).first()
    if j is None:
        raise not_found("Scan")
    return _out(j)
