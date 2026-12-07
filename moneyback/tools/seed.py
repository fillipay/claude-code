"""`make seed`: sources, state rules, staff + demo users, synthetic records, settlements. Idempotent."""

from __future__ import annotations

import argparse
import os
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, cast

import yaml
from mb_api.schemas import AddressIn, EntityIn, NameIn
from mb_api.services import profile as ps
from mb_core.config import get_settings
from mb_core.db.models import (
    DataSource,
    NotificationPrefs,
    Profile,
    ProfileAddress,
    ProfileEntity,
    ProfileName,
    Settlement,
    StateRule,
    User,
)
from mb_core.db.session import session_scope
from sqlalchemy import select

from tools.synth import generate as synth

ROOT = Path(__file__).resolve().parents[1]
STAFF = [
    ("ops@example.com", "ops"),
    ("reviewer@example.com", "ops"),
    ("support@example.com", "support"),
    ("admin@example.com", "admin"),
]


def _user(s: Any, email: str, role: str = "user") -> User:
    import hashlib

    u = s.scalars(select(User).where(User.email == email)).first()
    if u is None:
        u = User(
            clerk_user_id="dev_" + hashlib.sha256(email.encode()).hexdigest()[:20], email=email, role=role
        )
        s.add(u)
        s.flush()
        s.add(Profile(user_id=u.id))
        s.add(NotificationPrefs(user_id=u.id))
        s.flush()
    return cast(User, u)


def seed_reference(s) -> None:  # type: ignore[no-untyped-def]
    data = yaml.safe_load((ROOT / "data/seed.yaml").read_text())
    for row in data["data_sources"]:
        src = s.get(DataSource, row["code"]) or DataSource(code=row["code"])
        for k, v in row.items():
            setattr(src, k, v)
        s.add(src)
    for row in data["state_rules"]:
        r = s.get(StateRule, row["state"]) or StateRule(state=row["state"])
        for k, v in row.items():
            setattr(r, k, v)
        s.add(r)


def seed_demo_profiles(s) -> None:  # type: ignore[no-untyped-def]
    for person, email in zip(synth.DEMO_PEOPLE, ["maya@example.com", "robert@example.com"], strict=True):
        u = _user(s, email)
        p = s.scalars(select(Profile).where(Profile.user_id == u.id)).first()
        if p.names:
            continue
        pn = ProfileName(profile_id=p.id)
        ps.apply_name(
            pn,
            NameIn(
                kind="legal",
                first_name=person.first.title(),
                middle_name=person.middle or None,
                last_name=person.last.title(),
            ),
        )
        a = ProfileAddress(profile_id=p.id)
        ps.apply_address(
            a,
            AddressIn(
                line1=person.street.title(),
                city=person.city.title(),
                state=person.state,
                postal_code=person.zip5,
                from_year=person.from_year,
                to_year=person.to_year,
            ),
        )
        e = ProfileEntity(profile_id=p.id)
        ps.apply_entity(e, EntityIn(kind="bank", name=person.employer))
        s.add_all([pn, a, e])
        s.flush()
        s.refresh(p)
        p.completeness_score = ps.completeness(p)


def seed_settlements(s, reviewer: uuid.UUID) -> None:  # type: ignore[no-untyped-def]
    for item in synth.demo_settlements():
        if s.scalars(select(Settlement).where(Settlement.slug == item["slug"])).first():
            continue
        item = dict(item, claim_deadline=datetime.fromisoformat(item["claim_deadline"]))
        s.add(
            Settlement(
                **item,
                status="published",
                extracted_by="human",
                created_by=reviewer,
                reviewed_by=reviewer,
                reviewed_at=datetime.now(UTC),
            )
        )


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--rows", type=int, default=int(os.environ.get("SEED_ROWS", "5000")))
    ap.add_argument("--skip-records", action="store_true")
    a = ap.parse_args()
    if get_settings().env == "production":
        raise SystemExit("refusing to seed production")
    with session_scope() as s:
        seed_reference(s)
        for email, role in STAFF:
            _user(s, email, role)
        seed_demo_profiles(s)
        reviewer = _user(s, "reviewer@example.com", "ops")
        seed_settlements(s, reviewer.id)
    print("seeded reference data, staff, demo users, settlements")
    if a.skip_records:
        return
    from mb_workers.ingestion.pipeline import ingest_file

    out = ROOT / ".data/synth"
    for st in synth.STATES:
        path = synth.write_state_file(st, out, a.rows, 42)
        res = ingest_file(synth.STATES[st][0], path)
        print(f"{st}: {res.status} rows={res.report.get('rows_loaded')} duplicate={res.skipped_duplicate}")


if __name__ == "__main__":
    main()
