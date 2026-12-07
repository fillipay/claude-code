"""Scan a profile: SQL blocking (§9.3) → pure scoring (mb_core.matching) → upsert matches."""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass, field
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any, cast

from mb_core import matching as mm
from mb_core.db.models import DataSource, Match, Profile, ScanJob
from mb_core.logging import log
from sqlalchemy import select, text
from sqlalchemy.orm import Session

logger = logging.getLogger(__name__)

_RECORD_COLS = (
    "id, state, source_code, source_property_id, owner_type, first_norm, middle_norm, last_norm, "
    "business_norm, street_norm, city_norm, addr_state, zip5, holder_norm, reported_year, amount_cents"
)


@dataclass
class ScanStats:
    candidates: int = 0
    scored: int = 0
    likely: int = 0
    possible: int = 0
    new: int = 0
    changed: int = 0
    gone: int = 0
    removed: int = 0
    common_name_capped: bool = False
    states: list[str] = field(default_factory=list)
    new_match_ids: list[str] = field(default_factory=list)

    def as_json(self) -> dict[str, Any]:
        return {k: v for k, v in self.__dict__.items() if k != "new_match_ids"} | {"new_count": self.new}


def profile_view(p: Profile) -> mm.ProfileView:
    names: list[mm.NameVariant] = []
    for pn in p.names:
        if pn.kind == "business":
            names.append(mm.NameVariant("business", "", "", "", business=pn.business_norm or ""))
        else:
            kind = cast(mm.NameKind, pn.kind)
            names.append(mm.NameVariant(kind, pn.first_norm or "", pn.middle_norm or "", pn.last_norm or ""))
    addrs = [
        mm.ProfileAddress(
            str(a.id), a.street_norm or "", a.city_norm or "", a.state, a.zip5 or "", a.from_year, a.to_year
        )
        for a in p.addresses
    ]
    return mm.ProfileView(names, addrs, [e.name_norm for e in p.entities])


def target_states(s: Session, p: Profile) -> list[str]:
    ingested = sorted(
        {
            st
            for st in s.scalars(
                select(DataSource.state).where(
                    DataSource.kind == "unclaimed_property",
                    DataSource.status == "active",
                    DataSource.state.is_not(None),
                )
            )
            if st
        }
    )
    if p.scan_nationwide:
        return ingested
    own = {a.state for a in p.addresses}
    return [st for st in ingested if st in own]


def _record_view(row: Any) -> mm.RecordView:
    return mm.RecordView(
        owner_type=row.owner_type,
        first_norm=row.first_norm or "",
        middle_norm=row.middle_norm or "",
        last_norm=row.last_norm or "",
        business_norm=row.business_norm or "",
        street_norm=row.street_norm or "",
        city_norm=row.city_norm or "",
        addr_state=row.addr_state or "",
        zip5=row.zip5 or "",
        holder_norm=row.holder_norm or "",
        reported_year=row.reported_year,
    )


def block_candidates(
    s: Session, states: list[str], variants: list[mm.NameVariant], view: mm.ProfileView, stats: ScanStats
) -> dict[tuple[str, str], Any]:
    rows: dict[tuple[str, str], Any] = {}
    zips = [a.zip5 for a in view.addresses if a.zip5]
    streets = [a.street_norm for a in view.addresses if a.street_norm]
    person_keys = {
        (v.last, v.last_phonetic, v.first_initial) for v in variants if v.kind != "business" and v.last
    }
    for last, phon, fi in sorted(person_keys):
        params: dict[str, Any] = {
            "states": states,
            "last": last,
            "phon": phon,
            "fi": fi,
            "cap": mm.CANDIDATE_CAP + 1,
        }
        # Block A ∪ Block B
        where = (
            "state = ANY(:states) AND first_initial = :fi AND (last_norm = :last OR last_phonetic = :phon)"
        )
        found = s.execute(
            text(f"SELECT {_RECORD_COLS} FROM property_records WHERE {where} LIMIT :cap"), params
        ).all()
        if len(found) > mm.CANDIDATE_CAP:
            stats.common_name_capped = True
            log(logger, "scan.common_name_capped", count=len(found))
            params |= {"zips": zips or ["~"], "streets": streets or ["~"]}
            found = s.execute(
                text(
                    f"SELECT {_RECORD_COLS} FROM property_records WHERE {where} "
                    "AND (zip5 = ANY(:zips) OR street_norm = ANY(:streets)) LIMIT :cap"
                ),
                params,
            ).all()
        for r in found:
            rows[(r.source_code, r.source_property_id)] = r
    for v in variants:
        if v.kind == "business" and v.business:
            s.execute(text("SET LOCAL pg_trgm.similarity_threshold = 0.6"))
            found = s.execute(
                text(
                    f"SELECT {_RECORD_COLS} FROM property_records WHERE owner_type = 'business' "
                    "AND state = ANY(:states) AND business_norm % :biz LIMIT :cap"
                ),
                {"states": states, "biz": v.business, "cap": mm.CANDIDATE_CAP},
            ).all()
            for r in found:
                rows[(r.source_code, r.source_property_id)] = r
    stats.candidates = len(rows)
    return rows


def scan_profile(s: Session, profile_id: uuid.UUID) -> ScanStats:
    p = s.get(Profile, profile_id)
    if p is None:
        raise LookupError("profile not found")
    stats = ScanStats()
    view = profile_view(p)
    variants = mm.expand_name_variants(view.names)
    states = target_states(s, p)
    stats.states = states
    if not states or not variants:
        upsert_matches(s, p.id, {}, stats, scanned_sources=set())
        return stats
    candidates = block_candidates(s, states, variants, view, stats)
    results: dict[tuple[str, str], tuple[mm.Scored, Any]] = {}
    for key, row in candidates.items():
        best = mm.best_for_record(variants, view, _record_view(row))
        if best is not None:
            results[key] = (best, row)
    stats.scored = len(results)
    scanned_sources = {
        code
        for code in s.scalars(
            select(DataSource.code).where(DataSource.state.in_(states), DataSource.status == "active")
        )
    }
    upsert_matches(s, p.id, results, stats, scanned_sources=scanned_sources)
    return stats


def upsert_matches(
    s: Session,
    profile_id: uuid.UUID,
    results: dict[tuple[str, str], tuple[mm.Scored, Any]],
    stats: ScanStats,
    *,
    scanned_sources: set[str],
) -> None:
    now = datetime.now(UTC)
    existing = {
        (m.source_code, m.source_property_id): m
        for m in s.scalars(select(Match).where(Match.profile_id == profile_id))
    }
    for key, (scored, row) in results.items():
        ev = mm.evidence(scored.features, scored.variant)
        ev["amount_cents_seen"] = row.amount_cents
        m = existing.get(key)
        if m is None:
            m = Match(
                profile_id=profile_id,
                record_state=row.state,
                source_code=row.source_code,
                record_id=row.id,
                source_property_id=row.source_property_id,
                score=Decimal(str(scored.score)),
                tier=scored.tier,
                evidence=ev,
                matcher_version=mm.MATCHER_VERSION,
                status="active",
            )
            s.add(m)
            s.flush()
            stats.new += 1
            stats.new_match_ids.append(str(m.id))
        elif m.status == "dismissed":
            continue  # BR9 / Appendix B: never resurrect not_mine
        else:
            prev_amt = (m.evidence or {}).get("amount_cents_seen")
            if (
                prev_amt
                and row.amount_cents is not None
                and abs(row.amount_cents - prev_amt) / prev_amt > 0.10
            ):
                stats.changed += 1
            m.record_id = row.id
            m.score = Decimal(str(scored.score))
            m.tier = scored.tier
            m.evidence = ev
            m.matcher_version = mm.MATCHER_VERSION
            m.last_seen_at = now
            if m.status == "gone":
                m.status = "active"
        if scored.tier == "likely":
            stats.likely += 1
        else:
            stats.possible += 1
    # Matches not produced this time
    for key, m in existing.items():
        if key in results or m.status in ("dismissed", "claimed") or m.source_code not in scanned_sources:
            continue
        still_listed = s.execute(
            text("SELECT 1 FROM property_records WHERE source_code = :c AND source_property_id = :p"),
            {"c": m.source_code, "p": m.source_property_id},
        ).first()
        if still_listed is None:
            if m.status != "gone":
                m.status = "gone"
                stats.gone += 1
        elif m.user_verdict is None and not _has_claim(s, m.id):
            s.delete(m)
            stats.removed += 1


def _has_claim(s: Session, match_id: uuid.UUID) -> bool:
    return s.execute(text("SELECT 1 FROM claims WHERE match_id = :m"), {"m": match_id}).first() is not None


def run_scan_job(s: Session, job_id: uuid.UUID) -> ScanStats:
    job = s.get(ScanJob, job_id)
    if job is None:
        raise LookupError("scan job not found")
    job.status = "running"
    job.started_at = datetime.now(UTC)
    s.flush()
    try:
        stats = scan_profile(s, job.profile_id)
    except Exception as e:
        job.status = "failed"
        job.stats = {"error_type": type(e).__name__}
        job.finished_at = datetime.now(UTC)
        raise
    job.status = "done"
    job.stats = stats.as_json()
    job.finished_at = datetime.now(UTC)
    log(logger, "scan.done", scan_id=str(job_id), count=stats.scored, matcher_version=mm.MATCHER_VERSION)
    return stats
