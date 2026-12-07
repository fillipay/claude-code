"""Celery tasks: thin wrappers that open a session and call services."""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any, Literal, cast

from mb_core import claims as cfsm
from mb_core.db import partitions as parts
from mb_core.db.models import Claim, ClaimEvent, IngestionRun, Profile, ScanJob, Settlement, StateRule
from mb_core.db.session import session_scope
from mb_core.logging import log
from sqlalchemy import select, text

from mb_workers.celery_app import app
from mb_workers.ingestion import pipeline
from mb_workers.matching.scan import run_scan_job
from mb_workers.notifications import service as notify

logger = logging.getLogger(__name__)
REMATCH_CHUNK = 1000


@app.task(name="mb_workers.tasks.run_scan")
def run_scan(scan_id: str) -> dict[str, Any]:
    sid = uuid.UUID(scan_id)
    try:
        with session_scope() as s:
            stats = run_scan_job(s, sid)
            job = s.get(ScanJob, sid)
            assert job is not None
            profile = s.get(Profile, job.profile_id)
            assert profile is not None
            url = f"{_web()}/matches"
            if job.trigger == "user":
                first_scan = (
                    s.execute(
                        text("SELECT count(*) FROM scan_jobs WHERE profile_id = :p AND status = 'done'"),
                        {"p": profile.id},
                    ).scalar_one()
                    == 1
                )
                if first_scan:
                    notify.enqueue(
                        s,
                        profile.user_id,
                        "scan_complete",
                        f"scan_complete:{profile.id}",
                        {"match_count": stats.likely + stats.possible, "url": url},
                    )
            elif stats.new or stats.changed:
                day = datetime.now(UTC).date().isoformat()
                notify.enqueue(
                    s,
                    profile.user_id,
                    "new_matches",
                    f"new_matches:{day}",
                    {"count": stats.new + stats.changed, "url": url},
                    send_after=datetime.now(UTC) + timedelta(hours=1),
                )
            return stats.as_json()
    except Exception:
        with session_scope() as s:
            job = s.get(ScanJob, sid)
            if job is not None and job.status != "done":
                job.status = "failed"
                job.finished_at = datetime.now(UTC)
        raise


def _web() -> str:
    from mb_core.config import get_settings

    return get_settings().web_base_url


def enqueue_scan(profile_id: uuid.UUID, trigger: str) -> str:
    from mb_core.matching import MATCHER_VERSION

    with session_scope() as s:
        job = ScanJob(
            profile_id=profile_id, trigger=trigger, status="queued", matcher_version=MATCHER_VERSION
        )
        s.add(job)
        s.flush()
        jid = str(job.id)
    run_scan.delay(jid)
    return jid


@app.task(name="mb_workers.tasks.ingest_source_file")
def ingest_source_file(source_code: str, path: str) -> dict[str, Any]:
    res = pipeline.ingest_file(source_code, Path(path))
    if res.status == "swapped" and not res.skipped_duplicate:
        rematch_source.delay(source_code, str(res.run_id))
    return {"run_id": str(res.run_id), "status": res.status, "duplicate": res.skipped_duplicate}


@app.task(name="mb_workers.tasks.rematch_source")
def rematch_source(source_code: str, run_id: str) -> int:
    """REMATCH (§7.2 step 9): profiles scanning this state, in chunks."""
    with session_scope() as s:
        state = s.execute(
            text("SELECT state FROM data_sources WHERE code = :c"), {"c": source_code}
        ).scalar_one()
        ids = list(
            s.scalars(
                text(
                    "SELECT p.id FROM profiles p WHERE p.scan_nationwide OR EXISTS "
                    "(SELECT 1 FROM profile_addresses a WHERE a.profile_id = p.id AND a.state = :st)"
                ),
                {"st": state},
            )
        )
    for i in range(0, len(ids), REMATCH_CHUNK):
        rematch_chunk.delay([str(x) for x in ids[i : i + REMATCH_CHUNK]])
    log(logger, "rematch.enqueued", source_code=source_code, run_id=run_id, count=len(ids))
    return len(ids)


@app.task(name="mb_workers.tasks.rematch_chunk")
def rematch_chunk(profile_ids: list[str]) -> None:
    for pid in profile_ids:
        enqueue_scan(uuid.UUID(pid), "state_reload")


@app.task(name="mb_workers.tasks.dispatch_notifications")
def dispatch_notifications() -> int:
    with session_scope() as s:
        return notify.dispatch_due(s)


def transition_claim(
    s: Any, claim: Claim, to: str, actor: str, actor_user_id: uuid.UUID | None, note: str | None = None
) -> None:
    """Single path for every status change (writes claim_events, schedules reminders)."""
    cfsm.check_transition(claim.status, to, actor)  # type: ignore[arg-type]
    now = datetime.now(UTC)
    s.add(
        ClaimEvent(
            claim_id=claim.id,
            from_status=claim.status,
            to_status=to,
            actor=actor,
            actor_user_id=actor_user_id,
            note=note,
        )
    )
    claim.status = to
    claim.status_entered_at = now
    claim.reminders_sent = 0
    claim.next_reminder_at = _next_reminder(s, claim)


def _next_reminder(s: Any, claim: Claim) -> datetime | None:
    days = None
    if claim.kind == "property" and claim.state:
        rule = s.get(StateRule, claim.state)
        days = rule.typical_processing_days if rule else None
    return cfsm.next_reminder(
        cast(cfsm.ClaimStatus, claim.status),
        claim.status_entered_at,
        claim.reminders_sent,
        kind=cast(Literal["property", "settlement"], claim.kind),
        typical_processing_days=days,
    )


@app.task(name="mb_workers.tasks.claim_reminder_sweep")
def claim_reminder_sweep(now_iso: str | None = None) -> dict[str, int]:
    now = datetime.fromisoformat(now_iso) if now_iso else datetime.now(UTC)
    out = {"reminded": 0, "abandoned": 0, "expired": 0}
    with session_scope() as s:
        # auto-abandon after 90 days in started/preparing
        for c in s.scalars(
            select(Claim).where(
                Claim.status.in_(["started", "preparing"]),
                Claim.status_entered_at <= now - cfsm.ABANDON_AFTER,
            )
        ):
            transition_claim(s, c, "abandoned", "system", None, "no activity for 90 days")
            out["abandoned"] += 1
        # expire settlement claims past deadline before submission
        for c, _st in s.execute(
            select(Claim, Settlement)
            .join(Settlement, Settlement.id == Claim.settlement_id)
            .where(Claim.status.in_(["started", "preparing", "ready"]), Settlement.claim_deadline < now)
        ).all():
            transition_claim(s, c, "expired", "system", None, "settlement deadline passed")
            out["expired"] += 1
        for c in s.scalars(select(Claim).where(Claim.next_reminder_at <= now)):
            notify.enqueue(
                s,
                c.user_id,
                "claim_reminder",
                f"claim:{c.id}:{c.status}:{c.reminders_sent}",
                {"status": c.status.replace("_", " "), "url": f"{_web()}/claims/{c.id}"},
            )
            c.reminders_sent += 1
            c.next_reminder_at = _next_reminder(s, c)
            out["reminded"] += 1
    return out


@app.task(name="mb_workers.tasks.close_settlements")
def close_settlements() -> int:
    with session_scope() as s:
        res = s.execute(
            text(
                "UPDATE settlements SET status = 'closed', updated_at = now() "
                "WHERE status = 'published' AND claim_deadline < now() RETURNING id"
            )
        )
        return len(res.all())


@app.task(name="mb_workers.tasks.settlement_deadline_sweep")
def settlement_deadline_sweep(now_iso: str | None = None) -> int:
    """Deadline reminders at −14/−3/−1 days for open settlement claims (§11.3)."""
    now = datetime.fromisoformat(now_iso) if now_iso else datetime.now(UTC)
    n = 0
    with session_scope() as s:
        rows = s.execute(
            select(Claim, Settlement)
            .join(Settlement, Settlement.id == Claim.settlement_id)
            .where(Claim.status.in_(["started", "preparing", "ready"]), Settlement.status == "published")
        ).all()
        for c, st in rows:
            if st.claim_deadline is None:
                continue
            days_left = (st.claim_deadline - now).days
            for mark in (14, 3, 1):
                if days_left == mark - 1 or days_left == mark:
                    if notify.enqueue(
                        s,
                        c.user_id,
                        "settlement_deadline",
                        f"deadline:{c.id}:{mark}",
                        {
                            "title": st.title,
                            "deadline": st.claim_deadline.date().isoformat(),
                            "url": st.claim_url or "",
                        },
                    ):
                        n += 1
                    break
    return n


@app.task(name="mb_workers.tasks.purge_old_proofs")
def purge_old_proofs() -> int:
    from mb_core.config import get_settings
    from mb_core.storage import get_storage

    st = get_storage()
    n = 0
    with session_scope() as s:
        for c in s.scalars(
            select(Claim).where(
                Claim.paid_proof_s3_key.is_not(None),
                Claim.status.in_(["paid", "denied"]),
                Claim.status_entered_at < datetime.now(UTC) - timedelta(days=90),
            )
        ):
            st.delete(get_settings().s3_bucket_uploads, c.paid_proof_s3_key or "")
            c.paid_proof_s3_key = None
            n += 1
    return n


@app.task(name="mb_workers.tasks.drop_old_prev_partitions")
def drop_old_prev_partitions() -> int:
    n = 0
    with session_scope() as s:
        for code, finished in s.execute(
            select(IngestionRun.source_code, IngestionRun.finished_at).where(IngestionRun.status == "swapped")
        ).all():
            if finished and finished < datetime.now(UTC) - timedelta(days=7):
                s.execute(text(f"DROP TABLE IF EXISTS {parts.prev_name(code)}"))
                n += 1
    return n


@app.task(name="mb_workers.tasks.purge_user")
def purge_user(user_id: str) -> None:
    from mb_workers.account import purge_user as _purge

    _purge(uuid.UUID(user_id))


@app.task(name="mb_workers.tasks.build_export")
def build_export(export_id: str) -> None:
    from mb_workers.account import build_export as _build

    _build(uuid.UUID(export_id))


@app.task(name="mb_workers.tasks.extract_settlement")
def extract_settlement(settlement_id: str) -> str:
    from mb_workers.settlements.service import run_extraction

    return run_extraction(uuid.UUID(settlement_id))
