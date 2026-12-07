"""Ingestion pipeline (BLUEPRINT §7.2):
DISCOVER → ACQUIRE → STORE_RAW → PARSE → NORMALIZE → VALIDATE → STAGE → SWAP → REMATCH → NOTIFY
"""

from __future__ import annotations

import logging
import uuid
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Any

from mb_core.config import get_settings
from mb_core.crypto import sha256_hex
from mb_core.db import partitions as parts
from mb_core.db.models import DataSource, IngestionRun
from mb_core.db.session import get_engine, session_scope
from mb_core.logging import log
from mb_core.storage import Storage, get_storage
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from mb_workers.ingestion.adapters import get_adapter
from mb_workers.ingestion.adapters.base import CsvAdapter, PropertyRecordIn, Reject

logger = logging.getLogger(__name__)

MIN_PARSE_RATE = 0.98
ROW_DELTA = 0.20
VALUE_DELTA = 0.25
COPY_COLUMNS = (
    "id",
    "state",
    "source_code",
    "ingestion_run_id",
    "source_property_id",
    "owner_type",
    "owner_raw",
    "first_norm",
    "middle_norm",
    "last_norm",
    "business_norm",
    "first_initial",
    "last_phonetic",
    "co_owner_raw",
    "street_norm",
    "city_norm",
    "addr_state",
    "zip5",
    "holder_name",
    "holder_norm",
    "property_type",
    "amount_cents",
    "amount_band",
    "reported_year",
    "record_url",
)


class SourceNotApproved(Exception):
    pass


@dataclass
class ValidationReport:
    rows_total: int = 0
    rows_loaded: int = 0
    rows_rejected: int = 0
    value_total_cents: int = 0
    reject_reasons: dict[str, int] = field(default_factory=dict)
    sample_rejects: list[dict[str, Any]] = field(default_factory=list)
    drift: dict[str, list[str]] = field(default_factory=dict)
    checks: dict[str, Any] = field(default_factory=dict)
    outcome: str = "ok"  # ok | needs_review | failed

    def as_json(self) -> dict[str, Any]:
        return {
            "rows_total": self.rows_total,
            "rows_loaded": self.rows_loaded,
            "rows_rejected": self.rows_rejected,
            "value_total_cents": self.value_total_cents,
            "reject_reasons": self.reject_reasons,
            "sample_rejects": self.sample_rejects,
            "drift": self.drift,
            "checks": self.checks,
            "outcome": self.outcome,
        }


def _mask(value: str) -> str:
    """Admin sees rejected rows masked (§15)."""
    return value[:1] + "***" if value else ""


def assert_source_ingestible(src: DataSource | None, source_code: str) -> DataSource:
    if src is None:
        raise SourceNotApproved(f"{source_code}: unknown source")
    if not src.legal_approved or not src.legal_basis:
        raise SourceNotApproved(f"{source_code}: legal_approved is false or legal_basis missing (R5)")
    if src.method == "deeplink_only":
        raise SourceNotApproved(f"{source_code}: deeplink_only sources are never ingested")
    return src


def store_raw(storage: Storage, source_code: str, data: bytes, ext: str) -> tuple[str, str]:
    digest = sha256_hex(data)
    today = date.today()
    key = f"{source_code}/{today:%Y/%m/%d}/{digest}.{ext}"
    storage.put(get_settings().s3_bucket_raw, key, data)
    return digest, key


def _previous_swapped(s: Session, source_code: str, exclude: uuid.UUID) -> IngestionRun | None:
    return s.scalars(
        select(IngestionRun)
        .where(
            IngestionRun.source_code == source_code,
            IngestionRun.status == "swapped",
            IngestionRun.id != exclude,
        )
        .order_by(IngestionRun.finished_at.desc())
        .limit(1)
    ).first()


def validate_file_level(rep: ValidationReport, prev: IngestionRun | None) -> None:
    parse_rate = rep.rows_loaded / rep.rows_total if rep.rows_total else 0.0
    rep.checks["parse_rate"] = round(parse_rate, 4)
    if rep.drift.get("missing") or rep.drift.get("unknown"):
        rep.outcome = "failed"
        rep.checks["schema_drift"] = True
        return
    if rep.rows_total == 0 or parse_rate < MIN_PARSE_RATE:
        rep.outcome = "failed"
        return
    if prev and prev.rows_loaded:
        row_delta = abs(rep.rows_loaded - prev.rows_loaded) / prev.rows_loaded
        rep.checks["row_delta"] = round(row_delta, 4)
        if row_delta > ROW_DELTA:
            rep.outcome = "needs_review"
    if prev and prev.value_total_cents:
        value_delta = abs(rep.value_total_cents - prev.value_total_cents) / prev.value_total_cents
        rep.checks["value_delta"] = round(value_delta, 4)
        if value_delta > VALUE_DELTA:
            rep.outcome = "needs_review"


def _copy_rows(raw_conn: Any, table: str, rows: list[tuple[Any, ...]]) -> None:
    cols = ", ".join(COPY_COLUMNS)
    with raw_conn.cursor() as cur, cur.copy(f"COPY {table} ({cols}) FROM STDIN") as cp:
        for r in rows:
            cp.write_row(r)


def _row_tuple(rec: PropertyRecordIn, run_id: uuid.UUID) -> tuple[Any, ...]:
    def nz(v: str) -> str | None:
        return v or None

    return (
        uuid.uuid4(),
        rec.state,
        rec.source_code,
        run_id,
        rec.source_property_id,
        rec.owner_type,
        rec.owner_raw,
        nz(rec.first_norm),
        nz(rec.middle_norm),
        nz(rec.last_norm),
        nz(rec.business_norm),
        nz(rec.first_initial),
        nz(rec.last_phonetic),
        nz(rec.co_owner_raw),
        nz(rec.street_norm),
        nz(rec.city_norm),
        nz(rec.addr_state),
        nz(rec.zip5),
        nz(rec.holder_name),
        nz(rec.holder_norm),
        rec.property_type,
        rec.amount_cents,
        rec.amount_band,
        rec.reported_year,
        rec.record_url,
    )


def parse_and_stage(adapter: CsvAdapter, path: Path, run_id: uuid.UUID) -> ValidationReport:
    """Parse/normalize streaming into a LOGGED staging table with batch COPY."""
    rep = ValidationReport()
    rep.drift = adapter.column_contract().drift(adapter.header(path))
    if rep.drift["missing"] or rep.drift["unknown"]:
        rep.outcome = "failed"
        rep.checks["schema_drift"] = True
        return rep
    engine = get_engine()
    raw: Any = engine.raw_connection()
    seen: set[str] = set()
    try:
        with raw.cursor() as cur:
            for stmt in parts.create_staging_sql(adapter.source_code):
                cur.execute(stmt)
        batch: list[tuple[Any, ...]] = []
        st = parts.staging_name(adapter.source_code)
        for i, row in enumerate(adapter.parse(path), start=1):
            rep.rows_total += 1
            out = adapter.normalize(row)  # type: ignore[attr-defined]
            if isinstance(out, PropertyRecordIn) and out.source_property_id in seen:
                out = Reject("duplicate_property_id")
            if isinstance(out, Reject):
                rep.rows_rejected += 1
                rep.reject_reasons[out.reason] = rep.reject_reasons.get(out.reason, 0) + 1
                if len(rep.sample_rejects) < 20:
                    rep.sample_rejects.append(
                        {
                            "row": i,
                            "reason": out.reason,
                            "owner": _mask(row.get("OWNER_NAME", "") or row.get("LAST_NAME", "")),
                        }
                    )
                continue
            seen.add(out.source_property_id)
            rep.rows_loaded += 1
            rep.value_total_cents += out.amount_cents or 0
            batch.append(_row_tuple(out, run_id))
            if len(batch) >= 5000:
                _copy_rows(raw, st, batch)
                batch.clear()
        if batch:
            _copy_rows(raw, st, batch)
        with raw.cursor() as cur:
            for stmt in parts.staging_index_sql(adapter.source_code):
                cur.execute(stmt)
        raw.commit()
    except Exception:
        raw.rollback()
        raise
    finally:
        raw.close()
    return rep


def swap_partition(source_code: str) -> None:
    engine = get_engine()
    with engine.begin() as conn:
        has_current = bool(
            conn.execute(
                text("SELECT to_regclass(:n) IS NOT NULL"), {"n": parts.partition_name(source_code)}
            ).scalar()
        )
        conn.execute(text("SET LOCAL lock_timeout = '30s'"))
        for stmt in parts.swap_sql(source_code, has_current=has_current):
            conn.execute(text(stmt))


def rollback_partition(source_code: str) -> None:
    engine = get_engine()
    with engine.begin() as conn:
        if not conn.execute(
            text("SELECT to_regclass(:n) IS NOT NULL"), {"n": parts.prev_name(source_code)}
        ).scalar():
            raise RuntimeError(f"{source_code}: no previous partition to roll back to")
        for stmt in parts.rollback_sql(source_code):
            conn.execute(text(stmt))


@dataclass
class IngestResult:
    run_id: uuid.UUID
    status: str
    report: dict[str, Any]
    skipped_duplicate: bool = False


def ingest_file(source_code: str, path: Path, *, storage: Storage | None = None) -> IngestResult:
    """Run STORE_RAW → … → SWAP for one file. REMATCH/NOTIFY are enqueued by the caller."""
    storage = storage or get_storage()
    with session_scope() as s:
        assert_source_ingestible(s.get(DataSource, source_code), source_code)  # R5 gate comes first
    adapter = get_adapter(source_code)
    data = path.read_bytes()
    with session_scope() as s:
        digest, key = store_raw(storage, source_code, data, path.suffix.lstrip(".") or "csv")
        existing = s.scalars(
            select(IngestionRun).where(
                IngestionRun.source_code == source_code, IngestionRun.file_sha256 == digest
            )
        ).first()
        if existing is not None:
            return IngestResult(
                existing.id, existing.status, existing.validation_report or {}, skipped_duplicate=True
            )
        run = IngestionRun(source_code=source_code, file_sha256=digest, s3_key=key, status="parsing")
        s.add(run)
        s.flush()
        run_id = run.id

    log(logger, "ingest.parse", run_id=str(run_id), source_code=source_code)
    try:
        rep = parse_and_stage(adapter, path, run_id)
    except Exception as e:
        with session_scope() as s:
            r = s.get(IngestionRun, run_id)
            assert r is not None
            r.status = "failed"
            r.validation_report = {"outcome": "failed", "error_type": type(e).__name__}
            r.finished_at = datetime.now(UTC)
        raise

    with session_scope() as s:
        r = s.get(IngestionRun, run_id)
        assert r is not None
        if rep.outcome != "failed":
            validate_file_level(rep, _previous_swapped(s, source_code, run_id))
        r.rows_total, r.rows_loaded, r.rows_rejected = rep.rows_total, rep.rows_loaded, rep.rows_rejected
        r.value_total_cents = rep.value_total_cents
        r.validation_report = rep.as_json()
        r.status = {"failed": "failed", "needs_review": "needs_review"}.get(rep.outcome, "staged")
        status = r.status

    if status == "staged":
        swap_partition(source_code)
        with session_scope() as s:
            r = s.get(IngestionRun, run_id)
            assert r is not None
            r.status = "swapped"
            r.finished_at = datetime.now(UTC)
            status = "swapped"
    log(
        logger,
        "ingest.done",
        run_id=str(run_id),
        source_code=source_code,
        result=status,
        rows=rep.rows_loaded,
    )
    return IngestResult(run_id, status, rep.as_json())


def approve_run(run_id: uuid.UUID, approver: uuid.UUID) -> None:
    """Ops approves a needs_review run: swap the already-staged table."""
    with session_scope() as s:
        r = s.get(IngestionRun, run_id)
        if r is None or r.status != "needs_review":
            raise RuntimeError("run is not awaiting review")
        source = r.source_code
    swap_partition(source)
    with session_scope() as s:
        r = s.get(IngestionRun, run_id)
        assert r is not None
        r.status = "swapped"
        r.approved_by = approver
        r.finished_at = datetime.now(UTC)


def rollback_run(run_id: uuid.UUID) -> None:
    with session_scope() as s:
        r = s.get(IngestionRun, run_id)
        if r is None or r.status != "swapped":
            raise RuntimeError("only swapped runs can be rolled back")
        source = r.source_code
    rollback_partition(source)
    with session_scope() as s:
        r = s.get(IngestionRun, run_id)
        assert r is not None
        r.status = "rolled_back"
